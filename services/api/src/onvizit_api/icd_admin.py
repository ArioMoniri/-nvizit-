"""ICD table versions: imported from the admin panel, kept in PostgreSQL, activated one at a time.

An upload replaces one part of a table set (the ICD-10 list, the ICD-11 list or the ICD-10 to ICD-11
map), is converted and checked by :mod:`onvizit_protocols.icd_import` (the importer of the command
line), and becomes a new version built on an existing one. A new version is never in use until it is
activated. The built-in version is the committed WHO ICD-11 list with Turkish titles (ICD-11 only): it
is in use on a fresh install and can always be returned to. The inference service fetches the active
version (:func:`descriptor`, :func:`file_of`) and loads it with no restart.

Activating another version switches ``icd.enabled`` off: the self-check belongs to one set of tables and
has to pass again. Every import, activation, roll-back and deletion is one ``admin_audit.v1`` row with
counts, hashes and the source statement; no code title and no file content is written to a log.
"""

from __future__ import annotations

import asyncio
import hashlib
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols import icd_import
from onvizit_protocols.icd_import import Part, SourceError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, settings_store
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.config import Settings
from onvizit_api.models import IcdTableActivation, IcdTableFile, IcdTableVersion

BUILTIN = "builtin"
LOCK = "icd_tables"
MAX_VERSIONS = 20
TARGET = "icd_table_version"
ENABLED_KEY = "icd.enabled"
#: The committed WHO list and the side list, under the code tables directory (``knowledge/codes``).
WHO11_DIR = "who-icd11-mms-2026-01"
SIDE_FILE = Path("side") / "side_relevant_icd10.tsv"
_REPO_CODES = Path(__file__).resolve().parents[4] / "knowledge" / "codes"


@dataclass(frozen=True)
class Built:
    """A table directory in memory: its files by name and what the panel shows about it."""

    files: dict[str, bytes]
    summary: dict[str, Any]


def refused(exc: SourceError) -> SafeError:
    """A file the importer would not take. ``reason`` names the file and line, never a title."""
    return SafeError(
        "icd_source_refused",
        "Dosya içe aktarılamadı. Ayrıntı aşağıda; dosyayı ya da sütun eşlemesini düzeltip yeniden deneyin.",
        status_code=422,
        ids={"reason": str(exc)[:500]},
    )


def not_found() -> SafeError:
    return SafeError("icd_version_not_found", "Böyle bir tablo sürümü yok.", status_code=404)


# ---- building (plain functions: run off the event loop)


def codes_dir(settings: Settings) -> Path | None:
    """Where the committed code lists are: the configured directory, else the checkout's own."""
    root = Path(settings.icd_codes_dir) if settings.icd_codes_dir else _REPO_CODES
    return root if (root / WHO11_DIR).is_dir() else None


def side_categories(root: Path | None) -> frozenset[str]:
    """Tier A of the side list (applied under the recorded review); empty when the list is absent."""
    if root is None or not (root / SIDE_FILE).is_file():
        return frozenset()
    return frozenset(icd_import.side_categories(root / SIDE_FILE, "A"))


def build(parts: dict[str, Part], side: frozenset[str]) -> Built:
    """Compose the parts into a table directory, load it as the service will, and read it back."""
    with tempfile.TemporaryDirectory(prefix="onvizit-icd-") as tmp:
        out = Path(tmp) / "tables"
        summary = icd_import.compose(
            out,
            icd11=parts["icd11"],
            icd10=parts.get("icd10"),
            links=parts.get("map"),
            side=set(side),
            side_tiers="A" if side else "",
            side_review=icd_import.SIDE_REVIEW,
        )
        files = {path.name: path.read_bytes() for path in sorted(out.iterdir()) if path.is_file()}
    return Built(files, summary)


def parts_of(files: dict[str, bytes]) -> dict[str, Part]:
    with tempfile.TemporaryDirectory(prefix="onvizit-icd-") as tmp:
        for name, data in files.items():
            (Path(tmp) / Path(name).name).write_bytes(data)
        return icd_import.parts_of(Path(tmp))


@lru_cache(maxsize=2)
def _builtin(root: str) -> Built | None:
    try:
        part = icd_import.builtin_part(Path(root) / WHO11_DIR)
        return build({"icd11": part}, frozenset())
    except SourceError:
        return None


def builtin(settings: Settings) -> Built | None:
    """The built-in table set (WHO ICD-11, Turkish titles), or None when the list is not installed."""
    root = codes_dir(settings)
    return _builtin(str(root)) if root is not None else None


def rebuilt(base: Built | None, part: Part, side: frozenset[str]) -> Built:
    """``base`` with one part replaced. Without a base only an ICD-11 list can start a table set."""
    parts = parts_of(base.files) if base is not None else {}
    parts[part.kind] = part
    if "icd11" not in parts:
        raise SourceError("an ICD-11 list is needed first: there is no table set to build on")
    return build(parts, side)


# ---- the store


def _id(seq: int) -> str:
    return f"v{seq}"


def _seq(version: str) -> int | None:
    digits = version[1:]
    ok = version.startswith("v") and digits.isascii() and digits.isdigit() and len(digits) <= 15
    return int(digits) if ok else None


async def _active_id(db: AsyncSession, settings: Settings) -> str | None:
    last = (
        await db.execute(select(IcdTableActivation).order_by(IcdTableActivation.seq.desc()).limit(1))
    ).scalar_one_or_none()
    if last is None or last.version == BUILTIN:
        # The first call builds the list (about a second): off the event loop.
        return BUILTIN if await asyncio.to_thread(builtin, settings) is not None else None
    return last.version


async def _row(db: AsyncSession, version: str) -> IcdTableVersion | None:
    seq = _seq(version)
    return None if seq is None else await db.get(IcdTableVersion, seq)


async def _files(db: AsyncSession, seq: int) -> dict[str, bytes]:
    rows = (await db.execute(select(IcdTableFile).where(IcdTableFile.version_seq == seq))).scalars()
    return {row.name: bytes(row.content) for row in rows}


async def _built(db: AsyncSession, settings: Settings, version: str) -> Built | None:
    if version == BUILTIN:
        return builtin(settings)
    row = await _row(db, version)
    return None if row is None else Built(await _files(db, row.seq), dict(row.summary))


def _public(version: str, summary: dict[str, Any], active: str | None, **extra: Any) -> dict[str, Any]:
    return {
        "id": version,
        "builtin": version == BUILTIN,
        "state": "active" if version == active else "ready",
        "created_at": None,
        "created_by": None,
        "base": None,
        "changed": None,
        **extra,
        **{
            key: summary.get(key)
            for key in ("manifest_sha256", "synthetic", "editions", "rows", "map", "needs_side", "parts")
        },
    }


async def view(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    """What the panel lists: every version, newest first, the built-in one last; which one is active."""
    active = await _active_id(db, settings)
    rows = (await db.execute(select(IcdTableVersion).order_by(IcdTableVersion.seq.desc()))).scalars()
    versions = [
        _public(
            _id(row.seq),
            row.summary,
            active,
            created_at=iso(row.created_at),
            created_by=row.created_by,
            base=row.base,
            changed=row.changed,
        )
        for row in rows
    ]
    shipped = builtin(settings)
    if shipped is not None:
        versions.append(_public(BUILTIN, shipped.summary, active))
    manifest = next((v["manifest_sha256"] for v in versions if v["id"] == active), None)
    return {"active": active, "active_manifest_sha256": manifest, "versions": versions}


async def descriptor(db: AsyncSession, settings: Settings) -> dict[str, Any]:
    """For the inference service: the active version, its manifest hash and its files (names, hashes)."""
    active = await _active_id(db, settings)
    if active is None:
        return {"version_id": None, "manifest_sha256": None, "files": []}
    if active == BUILTIN:
        shipped = builtin(settings)
        assert shipped is not None  # noqa: S101 - _active_id names it only when it is there
        files = [
            {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
            for name, data in shipped.files.items()
        ]
        return {"version_id": BUILTIN, "manifest_sha256": shipped.summary["manifest_sha256"], "files": files}
    row = await _row(db, active)
    if row is None:
        return {"version_id": None, "manifest_sha256": None, "files": []}
    listed = await db.execute(
        select(IcdTableFile.name, IcdTableFile.sha256, func.octet_length(IcdTableFile.content))
        .where(IcdTableFile.version_seq == row.seq)
        .order_by(IcdTableFile.name)
    )
    files = [{"name": name, "sha256": sha, "bytes": size} for name, sha, size in listed]
    return {"version_id": active, "manifest_sha256": row.manifest_sha256, "files": files}


async def active_version(db: AsyncSession, settings: Settings) -> str | None:
    """The id of the version in use (``builtin``, ``v<seq>``), or None when there is none."""
    return await _active_id(db, settings)


async def files_of(db: AsyncSession, settings: Settings, version: str) -> dict[str, bytes]:
    """Every file of one version (the admin search indexes its codes); empty when it is not there."""
    built = await _built(db, settings, version)
    return {} if built is None else built.files


async def file_of(db: AsyncSession, settings: Settings, version: str, name: str) -> bytes | None:
    if version == BUILTIN:
        shipped = builtin(settings)
        return None if shipped is None else shipped.files.get(name)
    seq = _seq(version)
    if seq is None:
        return None
    row = await db.get(IcdTableFile, (seq, name))
    return None if row is None else bytes(row.content)


async def base_of(db: AsyncSession, settings: Settings, base: str | None) -> tuple[str | None, Built | None]:
    """The version an upload is built on: the one named, else the newest, else the built-in one."""
    if base:
        built = await _built(db, settings, base)
        if built is None:
            raise not_found()
        return base, built
    newest = (await db.execute(select(func.max(IcdTableVersion.seq)))).scalar_one_or_none()
    name = _id(newest) if newest is not None else BUILTIN
    built = await _built(db, settings, name)
    return (name, built) if built is not None else (None, None)


async def _audit(
    db: AsyncSession, actor: Principal, action: str, version: str, details: dict[str, Any]
) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type=TARGET,
        target_id=version,
        details={**details, "assertion": actor.assertion()},
    )


async def store(
    db: AsyncSession, settings: Settings, actor: Principal, kind: str, base: str | None, built: Built
) -> dict[str, Any]:
    """Keep a built table set as a new version (not active) and return it as the panel lists it."""
    await lock_chain(db, LOCK)
    held = (await db.execute(select(func.count()).select_from(IcdTableVersion))).scalar_one()
    if held >= MAX_VERSIONS:
        raise SafeError(
            "icd_too_many_versions",
            f"En çok {MAX_VERSIONS} tablo sürümü tutulur. Kullanılmayan bir sürümü silip yeniden deneyin.",
            status_code=409,
        )
    row = IcdTableVersion(
        created_at=utcnow(),
        created_by=actor.sub,
        base=base,
        changed=kind,
        manifest_sha256=built.summary["manifest_sha256"],
        summary=built.summary,
    )
    db.add(row)
    await db.flush()
    for name, data in built.files.items():
        digest = hashlib.sha256(data).hexdigest()
        db.add(IcdTableFile(version_seq=row.seq, name=name, sha256=digest, content=data))
    version = _id(row.seq)
    await _audit(
        db,
        actor,
        "icd.import",
        version,
        {
            "changed": kind,
            "base": base,
            "manifest_sha256": row.manifest_sha256,
            "rows": built.summary["rows"],
            "map": built.summary["map"],
            "source": built.summary["parts"][kind],
        },
    )
    await db.flush()
    active = await _active_id(db, settings)
    return _public(
        version,
        built.summary,
        active,
        created_at=iso(row.created_at),
        created_by=row.created_by,
        base=base,
        changed=kind,
    )


async def activate(
    db: AsyncSession,
    settings: Settings,
    actor: Principal,
    version: str,
    *,
    reason: str = "activate",
) -> dict[str, Any]:
    """Make ``version`` the one in use. Switches ``icd.enabled`` off when the tables change."""
    await lock_chain(db, LOCK)
    built = await _built(db, settings, version)
    if built is None:
        raise not_found()
    previous = await _active_id(db, settings)
    if previous == version:
        return {"active": version, "previous": previous, "enabled_switched_off": False}
    db.add(IcdTableActivation(version=version, reason=reason, activated_at=utcnow(), activated_by=actor.sub))
    snap = await settings_store.snapshot(db)
    switched = bool(snap.values[ENABLED_KEY])
    if switched:
        await settings_store.put(db, ENABLED_KEY, False, expected_version=snap.version, actor=actor)
    await _audit(
        db,
        actor,
        f"icd.{reason}",
        version,
        {
            "previous": previous,
            "manifest_sha256": built.summary["manifest_sha256"],
            "enabled_switched_off": switched,
        },
    )
    await db.flush()
    return {"active": version, "previous": previous, "enabled_switched_off": switched}


async def rollback(db: AsyncSession, settings: Settings, actor: Principal) -> dict[str, Any]:
    """Back to the version that was in use before the active one (the built-in one at the start)."""
    await lock_chain(db, LOCK)
    current = await _active_id(db, settings)
    history = (
        await db.execute(select(IcdTableActivation.version).order_by(IcdTableActivation.seq.desc()))
    ).scalars()
    for version in (*history, BUILTIN):
        if version != current and await _built(db, settings, version) is not None:
            return await activate(db, settings, actor, version, reason="rollback")
    raise SafeError("icd_nothing_to_roll_back", "Geri dönülecek önceki bir sürüm yok.", status_code=409)


async def delete(db: AsyncSession, settings: Settings, actor: Principal, version: str) -> None:
    await lock_chain(db, LOCK)
    row = await _row(db, version)
    if version == BUILTIN:
        raise SafeError("icd_builtin_version", "Yerleşik sürüm silinemez.", status_code=409)
    if row is None:
        raise not_found()
    if await _active_id(db, settings) == version:
        raise SafeError(
            "icd_version_active",
            "Etkin sürüm silinemez. Önce başka bir sürümü etkinleştirin.",
            status_code=409,
        )
    await _audit(
        db, actor, "icd.delete", version, {"manifest_sha256": row.manifest_sha256, "changed": row.changed}
    )
    await db.delete(row)
    await db.flush()
