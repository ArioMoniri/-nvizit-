"""#353 in the panel (issue 396): the booth's hearing prompts (come closer, step back, the noisy room, an
unclear answer) counted per kiosk and minute in ``metric_rollup`` (metric ``hearing``, series ``<kind>`` and
``<kind>|<kiosk>``), for the İzleme chart read per hour. A kind and a kiosk tag only: no audio, no
transcript, no session; the kiosk tag is the enrolled device's short id, the tunnel label, or a
hash of the address (the address itself is never stored).
"""

from __future__ import annotations

import hashlib
import time

from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.metric_rollup import Acc, minute, write_add

KINDS = ("far", "close", "noisy", "unclear")
METRIC = "hearing"


def kiosk_tag(kiosk: str) -> str:
    """A short, stable tag of a kiosk key (``deps.kiosk_id``): never an address."""
    kind, _, value = kiosk.partition(":")
    if kind == "device":
        return value[:8]
    if kind == "tunnel":
        return value[:24]
    return hashlib.sha256(kiosk.encode()).hexdigest()[:8]


async def record(db: AsyncSession, kind: str, kiosk: str, now: float | None = None) -> None:
    if kind not in KINDS:
        raise ValueError("unknown hearing prompt")
    acc = Acc()
    bucket = minute(time.time() if now is None else now)
    acc.add(bucket, METRIC, kind)  # the chart: every kiosk together
    acc.add(bucket, METRIC, f"{kind}|{kiosk_tag(kiosk)}")  # the table: per kiosk
    await write_add(db, acc)
