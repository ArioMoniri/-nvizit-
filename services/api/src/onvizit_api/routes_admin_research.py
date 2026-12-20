"""The admin panel's research page on the pod (RB-37): the records with story chunks, each chunk's sentence,
and playback of its voice-transformed audio.

Only ``platform_operator`` reads research (the rule of the cloud's research screen, research_corpus.py);
every opened record and every played chunk is audited. A record is named by its random research id and
its date only. Nothing here changes or exports anything; the retention loop and the withdrawal code are
the only ways a record goes.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import Text, cast, func, select

from onvizit_api import audit, research_story
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.models import ResearchRecord

router = APIRouter(prefix="/admin/v1/research", tags=["admin"])

READERS = ("platform_operator",)
PAGE_DEFAULT, PAGE_MAX = 50, 200
_HAS_CHUNKS = cast(ResearchRecord.object_keys, Text).like("%/chunks/%")


def _missing() -> SafeError:
    return SafeError("not_found", "Bulunamadı.", status_code=404)


async def _retention(request: Request) -> int | None:
    s = services(request)
    if s.live is not None:
        return (await s.live.get())["research.retention_days"]
    return s.settings.research_retention_days


def _delete_after(day: dt.date, days: int | None) -> str | None:
    return (day + dt.timedelta(days=days)).isoformat() if days is not None else None


async def _record(db: Any, research_id: str) -> ResearchRecord:
    try:
        rid = uuid.UUID(research_id)
    except ValueError:
        raise _missing() from None
    row = await db.get(ResearchRecord, rid)
    if row is None or not research_story.chunks_of(row):
        raise _missing()
    return row


async def _audit(db: Any, who: Any, action: str, row: ResearchRecord, **details: Any) -> None:
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="research_record",
        target_id=str(row.research_id),
        details={"roles": sorted(who.roles), **details},
    )


@router.get("")
async def research_list(request: Request, response: Response) -> dict[str, Any]:
    """Records with story chunks, newest first: date, language, chunk count, when retention deletes it."""
    await admin_principal(request, *READERS)
    try:
        offset = max(0, int(request.query_params.get("offset", "0")))
        limit = min(PAGE_MAX, max(1, int(request.query_params.get("limit", str(PAGE_DEFAULT)))))
    except ValueError:
        raise SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422) from None
    days = await _retention(request)
    async with tx(request) as db:
        total = (await db.execute(select(func.count()).where(_HAS_CHUNKS))).scalar_one()
        rows = (
            await db.execute(
                select(ResearchRecord)
                .where(_HAS_CHUNKS)
                .order_by(ResearchRecord.created_at.desc(), ResearchRecord.research_id)
                .offset(offset)
                .limit(limit)
            )
        ).scalars()
        items = [
            {
                "research_id": str(row.research_id),
                "created_at": row.created_at.isoformat(),
                "language": row.language,
                "chunks": len(research_story.chunks_of(row)),
                "delete_after": _delete_after(row.created_at, days),
            }
            for row in rows
        ]
    response.headers["Cache-Control"] = "no-store"
    return {"items": items, "total": total, "offset": offset, "limit": limit, "retention_days": days}


@router.get("/{research_id}")
async def research_open(research_id: str, request: Request, response: Response) -> dict[str, Any]:
    """One record's chunks with their sentences (already anonymised when stored); audited."""
    who = await admin_principal(request, *READERS)
    storage = services(request).storage
    days = await _retention(request)
    async with tx(request) as db:
        row = await _record(db, research_id)
        chunks = []
        for n, keys in research_story.chunks_of(row).items():
            text = None
            if "txt" in keys:
                try:
                    text = (await storage.get(keys["txt"])).decode("utf-8")
                except (OSError, KeyError, UnicodeDecodeError, SafeError):
                    text = None  # shown as unreadable; the audio may still play
            chunks.append({"n": n, "text": text, "audio": "wav" in keys})
        await _audit(db, who, "research.chunks_viewed", row, chunks=len(chunks))
    response.headers["Cache-Control"] = "no-store"
    return {
        "research_id": str(row.research_id),
        "created_at": row.created_at.isoformat(),
        "language": row.language,
        "delete_after": _delete_after(row.created_at, days),
        "chunks": chunks,
    }


@router.get("/{research_id}/chunks/{n}")
async def research_chunk_audio(research_id: str, n: int, request: Request) -> Response:
    """The voice-transformed audio of one chunk (WAV); audited."""
    who = await admin_principal(request, *READERS)
    storage = services(request).storage
    async with tx(request) as db:
        row = await _record(db, research_id)
        key = research_story.chunks_of(row).get(n, {}).get("wav")
        if key is None:
            raise _missing()
        try:
            data = await storage.get(key)
        except (OSError, KeyError, SafeError):
            raise _missing() from None
        await _audit(db, who, "research.chunk_played", row, n=n)
    return Response(data, media_type=research_story.WAV, headers={"Cache-Control": "no-store"})
