"""Helpers shared by the hash-chained tables."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


def lock_key(name: str) -> int:
    """Stable signed 64-bit advisory lock key for a chain name."""
    return int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big", signed=True)


async def lock_chain(db: AsyncSession, name: str) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": lock_key(name)})


@dataclass(frozen=True)
class ChainReport:
    ok: bool
    checked: int
    first_bad: str | None = None

    def as_dict(self) -> dict[str, object]:
        return {"ok": self.ok, "checked": self.checked, "first_bad": self.first_bad}
