"""Runtime settings in PostgreSQL: read as one snapshot, changed one key at a time.

``runtime_settings`` holds the changed keys, ``runtime_settings_history`` every change (write-once). The
whole table has one version: the number of the last change. A change names the version it was made
against, so two panels cannot overwrite each other unseen. Each change is one ``admin_audit.v1`` row with
the key, the old and the new value (host only for an address) and who made it; nothing here is logged.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api import settings_registry as reg
from onvizit_api.auth import Principal
from onvizit_api.canonical import utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.models import RuntimeSetting, RuntimeSettingChange

LOCK = "runtime_settings"
AUDIT_ACTION = "settings.update"


@dataclass(frozen=True)
class Snapshot:
    version: int
    values: dict[str, Any]
    #: Keys set from the panel (a row exists). The others are at their default.
    changed: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {"version": self.version, "values": self.values, "changed": list(self.changed)}


def unknown_key() -> SafeError:
    return SafeError("unknown_key", "Böyle bir ayar yok.", status_code=404)


def out_of_bounds(why: str = "") -> SafeError:
    """422 with the old value kept; ``why`` (a voice of the other sex) goes before the standard words."""
    words = "Değer bu ayarın sınırları dışında. Önceki değer korundu."
    return SafeError("out_of_bounds", f"{why} Önceki değer korundu." if why else words, status_code=422)


def model_not_allowed() -> SafeError:
    return SafeError(
        "model_not_allowed",
        "Bu model adı izinli modeller listesinde (model.allowed_names) yok. Önce adı listeye ekleyin ya da "
        "listeyi boşaltın, sonra model adını kaydedin. Önceki değer korundu.",
        status_code=422,
    )


def version_conflict() -> SafeError:
    return SafeError(
        "version_conflict",
        "Ayarlar bu sırada başka bir oturumda değişti. Sayfayı yenileyip yeniden deneyin.",
        status_code=409,
        retryable=True,
    )


async def snapshot(db: AsyncSession, overlay: dict[str, Any] | None = None) -> Snapshot:
    """Every key with its value now. A row whose key is gone or whose value no longer fits its bounds is
    passed over (the default stands). ``overlay`` carries the keys this process got from its bootstrap
    file, which win over the table because a restart applies them."""
    values = reg.defaults()
    version = 0
    changed = []
    for row in (await db.execute(select(RuntimeSetting).order_by(RuntimeSetting.key))).scalars():
        version = max(version, row.version)
        try:
            values[row.key] = reg.validate(row.key, row.value, rules=False, resolve=False)
        except reg.SettingRefused:
            continue
        changed.append(row.key)
    history = (await db.execute(select(func.max(RuntimeSettingChange.version)))).scalar_one_or_none()
    values.update(overlay or {})
    return Snapshot(max(version, history or 0), values, tuple(changed))


async def put(
    db: AsyncSession,
    key: str,
    value: Any,
    *,
    expected_version: int,
    actor: Principal,
    force: bool = False,
    deployment: str = "",
    backups_dir: str = "",
) -> Snapshot:
    """Store ``value`` under ``key`` and return the new snapshot. Refused, with the old value kept, when
    the key is unknown (404), a restart applies it (409), the key is the on-prem profile's and
    ``deployment`` is not ``onprem`` (409), the caller's version is stale (409) or the value breaks its
    bounds or a rule that spans keys (422); a folder of this server must exist and lie outside
    ``backups_dir`` (422). Saving the value already stored changes nothing."""
    if key not in reg.REGISTRY:
        raise unknown_key()
    if key in reg.ONPREM_ONLY_KEYS and deployment != "onprem":
        raise SafeError(
            "onprem_only",
            "Bu ayar yalnızca hastane sunucusundaki kurulumda vardır.",
            status_code=409,
        )
    if key in reg.RESTART_KEYS:
        raise SafeError(
            "restart_apply_unavailable",
            "Bu ayar yeniden başlatma ile uygulanır; şimdilik kurulum aracından değiştirilir.",
            status_code=409,
        )
    await lock_chain(db, LOCK)
    current = await snapshot(db)
    if expected_version != current.version:
        raise version_conflict()
    try:
        reg.validate(key, value, current=current.values)
        reg.check_server_folder(key, value, backups_dir=backups_dir)
    except reg.SettingRefused as refused:
        if refused.code == "model_not_allowed":
            raise model_not_allowed() from refused
        raise out_of_bounds(refused.message_tr) from refused
    old = current.values[key]
    if old == value and type(old) is type(value):
        return current
    version, now = current.version + 1, utcnow()
    row = await db.get(RuntimeSetting, key)
    if row is None:
        db.add(RuntimeSetting(key=key, value=value, version=version, updated_at=now, updated_by=actor.sub))
    else:
        row.value, row.version, row.updated_at, row.updated_by = value, version, now, actor.sub
    db.add(
        RuntimeSettingChange(
            version=version,
            key=key,
            old_value=old,
            new_value=value,
            forced=force,
            changed_at=now,
            changed_by=actor.sub,
        )
    )
    spec = reg.REGISTRY[key]
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=AUDIT_ACTION,
        target_type="runtime_setting",
        target_id=key,
        details={
            "old": reg.audit_value(key, old),
            "new": reg.audit_value(key, value),
            "version": version,
            "forced": force,
            "takes_effect": spec.takes_effect,
            "applied_by": spec.applied_by,
            "assertion": actor.assertion(),
        },
    )
    await db.flush()
    return Snapshot(version, {**current.values, key: value}, tuple(sorted({*current.changed, key})))


LIVE_TTL_S = 15.0


class LiveValues:
    """The settings as this process reads them for a switch it applies itself (research capture), at
    most :data:`LIVE_TTL_S` seconds old."""

    def __init__(self, sessionmaker: Any, clock: Any = None) -> None:
        self._sessionmaker = sessionmaker
        self._clock = clock or time.monotonic
        self._values: dict[str, Any] | None = None
        self._at = 0.0

    async def get(self) -> dict[str, Any]:
        now = self._clock()
        if self._values is None or now - self._at >= LIVE_TTL_S:
            async with self._sessionmaker() as db:
                self._values = (await snapshot(db)).values
            self._at = now
        return self._values
