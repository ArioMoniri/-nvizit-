"""Departments learnt from the live appointment service, so no list from the hospital IT is needed.

Every lookup that returns appointments records each distinct department they name (its code and name
as sent, nothing else: no T.C. number, appointment, time or doctor) in ``department_discovered``, with
the first and last day it was seen and how many lookups named it.

A newly seen department gets a suggested question pack by its name (after
:func:`onvizit_api.department_routes.match_key` folding):

* ``exact``: the name is a pack's code or Turkish name, or one part of it ("İç Hastalıkları" of
  "Dahiliye (İç Hastalıkları)");
* ``alias``: a common other name of that department (:data:`ALIASES`, "Cildiye" for dermatoloji);
* ``partial``: a pack's name inside it ("Çocuk Kardiyolojisi"); only shown, never applied.

An ``exact`` or ``alias`` suggestion for a department that no route, alias or pack matches yet is
applied at once as an alias with ``source`` ``auto`` (audited as ``forms.alias_auto``). The admin can
take it back in *Bölüm formları* (``forms.alias_auto_reverted``); it is then never applied again. Every
other department stays on the general pack and is listed as *Yeni görülen bölümler* with its
suggestion and a one-click map.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Mapping
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.canonical import utcnow
from onvizit_api.department_routes import FALLBACK, MAX_LABEL, match_key, resolve, set_alias
from onvizit_api.models import DepartmentDiscovered, DepartmentRouteAlias

log = logging.getLogger("onvizit.department_discovery")

SYSTEM_ACTOR = {"actor_sub": "department-discovery", "actor_realm": "system"}
APPLIED = ("exact", "alias")

#: Other names the appointment services use for a department, per question pack (folded with
#: ``match_key``). Names only: what a department is called, not clinical content.
ALIASES: dict[str, tuple[str, ...]] = {
    "beyin_cerrahisi": ("beyin cerrahisi", "nöroşirürji", "beyin ve sinir cerrahisi"),
    "dahiliye": ("iç hastalıkları", "genel dahiliye", "iç hastalıkları dahiliye"),
    "dermatoloji": ("cildiye", "deri ve zührevi hastalıkları", "deri hastalıkları", "deri ve zührevi"),
    "dis_hekimligi": ("diş", "ağız ve diş sağlığı", "ağız diş ve çene cerrahisi", "diş hastalıkları"),
    "endokrinoloji": ("endokrinoloji ve metabolizma hastalıkları", "endokrin"),
    "enfeksiyon_hastaliklari": ("enfeksiyon", "enfeksiyon hastalıkları ve klinik mikrobiyoloji"),
    "fiziksel_tip_rehabilitasyon": (
        "fizik tedavi",
        "fizik tedavi ve rehabilitasyon",
        "ftr",
        "fiziksel tıp",
    ),
    "gastroenteroloji": ("gastro", "gastroenteroloji hepatoloji"),
    "gogus_hastaliklari": ("göğüs", "göğüs hastalıkları ve tüberküloz", "pulmonoloji"),
    "goz_hastaliklari": ("göz", "oftalmoloji", "göz hastalıkları ve cerrahisi"),
    "kadin_dogum": (
        "kadın doğum",
        "kadın hastalıkları",
        "jinekoloji",
        "jinekoloji ve obstetrik",
        "kadın hastalıkları ve doğum",
    ),
    "kalp_damar_cerrahisi": ("kalp damar cerrahisi", "kvc", "kalp ve damar"),
    "kardiyoloji": ("kalp hastalıkları",),
    "kulak_burun_bogaz": ("kbb", "kulak burun boğaz hastalıkları"),
    "noroloji": ("sinir hastalıkları",),
    "ortopedi": ("ortopedi ve travmatoloji", "ortopedi travmatoloji"),
    "pediatri": ("çocuk sağlığı ve hastalıkları", "çocuk hastalıkları", "çocuk", "pediatri"),
    "plastik_cerrahi": ("plastik", "plastik ve rekonstrüktif cerrahi", "estetik cerrahi"),
    "psikiyatri": ("ruh sağlığı ve hastalıkları", "ruh sağlığı"),
    "tibbi_onkoloji": ("onkoloji",),
}
#: Too general to suggest a pack by being inside a longer name.
_NOT_PARTIAL = {FALLBACK, "cocuk", "goz", "dis", "gogus", "plastik", "gastro", "enfeksiyon"}


def _parts(name: str) -> list[str]:
    """The name and each part of it: "A (B)" and "A / B" are A and B too."""
    return [name, *re.split(r"[()/]", name)]


def pack_keys(packs: Mapping[str, str]) -> dict[str, tuple[str, str]]:
    """Match key -> (pack, ``exact`` or ``alias``); an exact key wins over an alias of another pack."""
    keys: dict[str, tuple[str, str]] = {}
    for pack, names in ALIASES.items():
        if pack in packs:
            for alias in names:
                if key := match_key(alias):
                    keys.setdefault(key, (pack, "alias"))
    for pack, name in packs.items():
        for text in (pack, pack.replace("_", " "), *_parts(name)):
            if key := match_key(text):
                keys[key] = (pack, "exact")
    return keys


def suggest(code: str, name: str, packs: Mapping[str, str]) -> tuple[str | None, str]:
    """``(pack, exact | alias | partial | none)`` for a department's code and name."""
    keys = pack_keys(packs)
    wanted = [k for k in (match_key(name), match_key(code)) if k and not k.isdigit()]
    for key in wanted:
        if key in keys:
            return keys[key]
    for key in wanted:
        inside = [
            (len(k), pack)
            for k, (pack, _) in keys.items()
            if k not in _NOT_PARTIAL and f" {k} " in f" {key} "
        ]
        if inside:
            return max(inside)[1], "partial"
    return None, "none"


def _key(code: str, name: str) -> str:
    return (match_key(code) or match_key(name))[:MAX_LABEL]


async def record(
    db: AsyncSession,
    departments: Iterable[tuple[str | None, ...]],
    packs: Mapping[str, str],
) -> list[str]:
    """Counts each distinct department of one lookup's answer (``(code, name)`` or ``(code, name, id)``);
    applies an exact or alias suggestion of one seen for the first time when nothing routes it yet (a
    route of the imported department list, matched by its id or code, always does). Returns the match
    keys applied. Runs in a savepoint and never fails the lookup."""
    seen: dict[str, tuple[str, str]] = {}
    ids: dict[str, str] = {}
    for entry in departments:
        code, name = (entry[0] or "").strip()[:64], (entry[1] or "").strip()[:MAX_LABEL]
        if key := _key(code, name):
            seen.setdefault(key, (code, name))
            if len(entry) > 2 and entry[2]:
                ids.setdefault(key, str(entry[2]).strip()[:16])
    if not seen:
        return []
    applied: list[str] = []
    try:
        async with db.begin_nested():
            today = utcnow().date()
            for key, (code, name) in sorted(seen.items()):
                pack, kind = suggest(code, name, packs)
                stmt = insert(DepartmentDiscovered).values(
                    match_key=key, code=code, name=name, first_seen=today, last_seen=today, count=1,
                    suggested=pack, suggestion=kind, state="new",
                )  # fmt: skip
                stmt = stmt.on_conflict_do_update(
                    index_elements=["match_key"],
                    set_={
                        "count": DepartmentDiscovered.count + 1,
                        "last_seen": stmt.excluded.last_seen,
                        "code": stmt.excluded.code,
                        "name": stmt.excluded.name,
                    },
                ).returning(literal_column("(xmax = 0)").label("inserted"))
                inserted = bool((await db.execute(stmt)).scalar_one())
                if inserted and await _first_seen(db, key, code, name, pack, kind, packs, ids.get(key)):
                    applied.append(key)
    except Exception:  # noqa: BLE001 - discovery is a side table; the patient's lookup goes on
        log.warning("department_discovery_failed", exc_info=False)
        return []
    return applied


async def _first_seen(
    db: AsyncSession,
    key: str,
    code: str,
    name: str,
    pack: str | None,
    kind: str,
    packs: Mapping[str, str],
    service_id: str | None = None,
) -> bool:
    row = await db.get(DepartmentDiscovered, key)
    assert row is not None
    if (await resolve(db, code or None, name or None, packs, service_id=service_id)).matched:
        row.state = "routed"
        return False
    if pack is None or kind not in APPLIED:
        return False
    label = code or name
    added = await db.execute(
        insert(DepartmentRouteAlias)
        .values(
            match_key=key,
            label=label[:MAX_LABEL],
            department=pack,
            updated_at=utcnow(),
            updated_by=SYSTEM_ACTOR["actor_sub"],
            source="auto",
        )  # fmt: skip
        .on_conflict_do_nothing(index_elements=["match_key"])
        .returning(DepartmentRouteAlias.match_key)
    )
    if added.scalar_one_or_none() is None:
        row.state = "routed"
        return False
    row.state = "auto"
    await audit.write(
        db, audit.ADMIN, **SYSTEM_ACTOR, action="forms.alias_auto", target_type="department_route_alias",
        target_id=key, details={"department": pack, "suggestion": kind, "source": "auto"},
    )  # fmt: skip
    return True


async def listing(db: AsyncSession, packs: Mapping[str, str]) -> list[dict[str, Any]]:
    """Every department seen, newest first, with where it is routed now (``routed_to``, ``via``)."""
    rows = (
        await db.execute(
            select(DepartmentDiscovered).order_by(
                DepartmentDiscovered.last_seen.desc(), DepartmentDiscovered.match_key
            )
        )
    ).scalars()
    out = []
    for row in rows:
        found = await resolve(db, row.code or None, row.name or None, packs)
        out.append(
            {
                "match_key": row.match_key,
                "code": row.code,
                "name": row.name,
                "first_seen": row.first_seen.isoformat(),
                "last_seen": row.last_seen.isoformat(),
                "count": row.count,
                "suggested": row.suggested,
                "suggestion": row.suggestion,
                "state": row.state,
                "routed_to": found.pack if found.matched else None,
                "via": found.via,
            }
        )
    return out


def _not_found() -> SafeError:
    return SafeError("not_found", "Bulunamadı.", status_code=404)


async def map_to(
    db: AsyncSession,
    key: str,
    department: str,
    packs: Mapping[str, str],
    *,
    actor_sub: str,
    actor_realm: str,
) -> dict[str, Any]:
    """The admin's one-click map: an alias of the department's code (else its name) to ``department``."""
    row = await db.get(DepartmentDiscovered, key, with_for_update=True)
    if row is None:
        raise _not_found()
    done = await set_alias(
        db, row.code or row.name, department, packs, actor_sub=actor_sub, actor_realm=actor_realm
    )
    row.state = "mapped"
    return done


async def revert(db: AsyncSession, key: str, *, actor_sub: str, actor_realm: str) -> dict[str, Any]:
    """Takes back an automatic alias: the department goes back to the general pack until it is mapped,
    and is never applied automatically again."""
    row = await db.get(DepartmentDiscovered, key, with_for_update=True)
    if row is None or row.state != "auto":
        raise _not_found()
    alias = await db.get(DepartmentRouteAlias, key)
    if alias is not None and alias.source == "auto":
        await db.delete(alias)
    row.state = "reverted"
    await audit.write(
        db, audit.ADMIN, actor_sub=actor_sub, actor_realm=actor_realm, action="forms.alias_auto_reverted",
        target_type="department_route_alias", target_id=key, details={"department": row.suggested},
    )  # fmt: skip
    return {"match_key": key, "state": "reverted"}
