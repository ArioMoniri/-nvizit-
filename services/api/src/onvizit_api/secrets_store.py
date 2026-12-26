"""The write-only secrets store of the admin panel (contract section 9, ``runtime_secret``).

A secret is set, rotated or deleted from the panel and sealed with the installation's key before it is
stored. The panel only ever reads whether a secret is set, a short fingerprint and when it last changed;
the value goes to the processes that use it (``GET /internal/secrets`` for the speech and model service,
:class:`LiveSecrets` in this one), which re-read it within :data:`TTL_S` seconds, so a change needs no
restart. An audit row records the name and the action, never the value or its fingerprint.
"""

from __future__ import annotations

import base64
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.crypto import KeyProvider, Sealed, open_sealed, seal
from onvizit_api.models import RuntimeSecret

#: name -> the process that reads it. ``database.password`` is not here: the installer owns it.
SECRETS: dict[str, str] = {
    "appointments.api_key": "api",
    "previsit_query.token": "api",
    "model.api_key": "inference",
    "stt.api_key": "inference",
    "tts.api_key": "inference",
    "mascot.generator_key": "inference",
    "elevenlabs.api_key": "inference",
    "higgsfield.api_key": "inference",
}
#: Written as ``<key id>:<key secret>``, the form the provider's Authorization header takes.
PAIRED = frozenset({"higgsfield.api_key"})
MAX_LENGTH = 4096
#: A token the hospital's systems present (the query API, contract section 17) is chosen, not issued by
#: a provider: it has to be long enough not to be guessed.
MIN_LENGTH = {"previsit_query.token": 32}
TTL_S = 15.0
WRITERS = ("platform_operator",)


def fingerprint(value: str) -> str:
    """Short, non-reversible marker so two keys can be told apart."""
    return hashlib.sha256(value.encode()).hexdigest()[:8]


def _aad(name: str) -> bytes:
    return f"runtime_secret|{name}".encode()


def unknown_secret() -> SafeError:
    return SafeError("unknown_secret", "Böyle bir anahtar yok.", status_code=404)


def check_value(name: str, value: str) -> str:
    value = value.strip()
    printable = value.isascii() and value.isprintable() and " " not in value
    paired = name not in PAIRED or (value.count(":") == 1 and all(value.split(":")))
    short = len(value) < MIN_LENGTH.get(name, 1)
    if not value or len(value) > MAX_LENGTH or short or not printable or not paired:
        raise SafeError(
            "secret_invalid",
            "Anahtar boş, çok kısa, çok uzun ya da geçersiz karakter içeriyor"
            + (" (biçim: anahtar-kimliği:anahtar-gizlisi)" if name in PAIRED else "")
            + (f" (en az {MIN_LENGTH[name]} karakter)" if name in MIN_LENGTH else "")
            + ".",
            status_code=422,
        )
    return value


def _sealed_doc(sealed: Sealed) -> dict[str, str]:
    b64 = base64.b64encode
    return {
        "ct": b64(sealed.ciphertext).decode(),
        "nonce": b64(sealed.nonce).decode(),
        "wk": sealed.wrapped_key,
        "kid": sealed.key_id,
    }


async def _open(keys: KeyProvider, row: RuntimeSecret) -> str:
    doc = row.sealed
    sealed = Sealed(base64.b64decode(doc["ct"]), base64.b64decode(doc["nonce"]), doc["wk"], doc["kid"])
    return (await open_sealed(keys, sealed, _aad(row.name))).decode()


def _view(name: str, row: RuntimeSecret | None) -> dict[str, Any]:
    return {
        "name": name,
        "used_by": SECRETS[name],
        "paired": name in PAIRED,
        "set": row is not None,
        "fingerprint": row.fingerprint if row else None,
        "updated_at": iso(row.updated_at) if row else None,
        "version": row.version if row else 0,
    }


async def status(db: AsyncSession) -> list[dict[str, Any]]:
    rows = {r.name: r for r in (await db.execute(select(RuntimeSecret))).scalars()}
    return [_view(name, rows.get(name)) for name in SECRETS]


async def put(db: AsyncSession, keys: KeyProvider, name: str, value: str, actor: Principal) -> dict[str, Any]:
    if name not in SECRETS:
        raise unknown_secret()
    value = check_value(name, value)
    row = await db.get(RuntimeSecret, name, with_for_update=True)
    sealed = _sealed_doc(await seal(keys, value.encode(), _aad(name)))
    now, print_ = utcnow(), fingerprint(value)
    action = "secret.rotate" if row is not None else "secret.set"
    if row is None:
        row = RuntimeSecret(
            name=name, sealed=sealed, fingerprint=print_, version=1, updated_at=now, updated_by=actor.sub
        )
        db.add(row)
    else:
        row.sealed, row.fingerprint, row.version = sealed, print_, row.version + 1
        row.updated_at, row.updated_by = now, actor.sub
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type="runtime_secret",
        target_id=name,
        details={"version": row.version, "assertion": actor.assertion()},
    )
    await db.flush()
    return _view(name, row)


async def remove(db: AsyncSession, name: str, actor: Principal) -> None:
    if name not in SECRETS:
        raise unknown_secret()
    gone = await db.execute(
        delete(RuntimeSecret).where(RuntimeSecret.name == name).returning(RuntimeSecret.name)
    )
    if gone.scalar_one_or_none() is None:
        return
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action="secret.delete",
        target_type="runtime_secret",
        target_id=name,
        details={"assertion": actor.assertion()},
    )


async def values(db: AsyncSession, keys: KeyProvider, process: str) -> dict[str, str]:
    """The plain values of the secrets ``process`` reads. For the internal route and :class:`LiveSecrets`."""
    rows = (await db.execute(select(RuntimeSecret))).scalars()
    return {row.name: await _open(keys, row) for row in rows if SECRETS.get(row.name) == process}


@dataclass
class LiveSecrets:
    """This process's secrets, re-read at most every :data:`TTL_S` seconds. ``fallback`` holds the values
    from the start environment, used while the panel has set none."""

    sessionmaker: async_sessionmaker[AsyncSession]
    keys: KeyProvider
    fallback: dict[str, str]
    clock: Callable[[], float] = time.monotonic

    def __post_init__(self) -> None:
        self._values: dict[str, str] = {}
        self._at: float | None = None

    async def refresh(self) -> None:
        now = self.clock()
        if self._at is not None and now - self._at < TTL_S:
            return
        self._at = now
        async with self.sessionmaker() as db:
            self._values = await values(db, self.keys, "api")

    def get(self, name: str) -> str:
        return self._values.get(name) or self.fallback.get(name, "")

    def getter(self, name: str) -> Callable[[], str]:
        return lambda: self.get(name)
