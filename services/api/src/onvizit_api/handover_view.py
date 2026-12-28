"""C-FLOW v1.0.1: the proxy handover's three steps (``onvizit_protocols.handover``).

``POST /sessions/{id}/handover/accept`` (the relative handed the device to the patient, «Hasta
şimdi yanıtlayacak»), ``/handover/decline`` («Hasta şu anda yanıt veremiyor») and ``/handover/return``
(after «Teşekkür ederiz. Lütfen cihazı yakınınıza geri verin.»). Each writes one event the engine
replays; the items handed over are the ones the ``handover`` screen carries (``state.handover.item_ids``),
never the client's.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import consent
from onvizit_api.engine_adapter import get, to_plain, triage_of

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService

ACCEPTED = "handover_accepted"
DECLINED = "handover_declined"
RETURNED = "handover_returned"


async def decide(svc: BoothService, db: AsyncSession, session_id: uuid.UUID, accept: bool) -> dict[str, Any]:
    """The relative's choice on the ``handover`` screen (409 ``invalid_screen`` elsewhere)."""
    loaded = await svc.load_open(db, session_id)
    await svc.require_scope(db, session_id, consent.HEALTH_DATA)
    svc.require_screen(loaded, "handover")
    items = list((to_plain(get(loaded.state, "handover")) or {}).get("item_ids") or [])
    before = triage_of(loaded.state), get(loaded.state, "screen")
    await svc.append(db, loaded, ACCEPTED if accept else DECLINED, {"item_ids": items})
    return await svc.finish(db, loaded, *before)


async def give_back(svc: BoothService, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
    """The device is back with the relative (``handover_return`` screen only)."""
    loaded = await svc.load_open(db, session_id)
    await svc.require_scope(db, session_id, consent.HEALTH_DATA)
    svc.require_screen(loaded, "handover_return")
    before = triage_of(loaded.state), get(loaded.state, "screen")
    await svc.append(db, loaded, RETURNED, {})
    return await svc.finish(db, loaded, *before)
