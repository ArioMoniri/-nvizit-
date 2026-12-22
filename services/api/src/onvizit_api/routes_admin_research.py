"""The admin panel's research page on the pod (RB-37): the records with story chunks, each chunk's sentence,
and playback of its audio (the patient's own voice on the pod, owner decision 96).

Only ``platform_operator`` reads research (the rule of the cloud's research screen, research_corpus.py);
every opened record, every played chunk and every batch download is audited. A record is named by its random
research id and its date only. The batch download (owner decision 55) is one zip of the selected records'
dated folders with a manifest; nothing here changes a record: the retention loop and the withdrawal code are
the only ways a record goes.
"""

from __future__ import annotations

import datetime as dt
import io
import json
import uuid
import zipfile
from typing import Annotated, Any

from fastapi import APIRouter, Body, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import Text, cast, func, select

from onvizit_api import audit, research_story
from onvizit_api.deps import admin_principal, services, tx
from onvizit_api.models import ResearchReading, ResearchRecord

router = APIRouter(prefix="/admin/v1/research", tags=["admin"])

READERS = ("platform_operator",)
PAGE_DEFAULT, PAGE_MAX = 50, 200
#: Most records in one batch download, and the most bytes of files it may carry.
BATCH_MAX_RECORDS, BATCH_MAX_BYTES = 500, 2 * 1024**3
MANIFEST_SCHEMA = "onvizit.research_batch.v1"
_HAS_CHUNKS = cast(ResearchRecord.object_keys, Text).like("%/chunks/%")


def _missing() -> SafeError:
    return SafeError("not_found", "Bulunamadı.", status_code=404)


async def _retention(request: Request) -> int | None:
    s = services(request)
    if s.live is not None:
        return (await s.live.get())["research.retention_days"]
    return s.settings.research_retention_days


def _reading(r: ResearchReading | None) -> dict[str, Any]:
    """RB-63: ``completion`` and ``stopped_at_word`` of a record's read-aloud (null when not counted)."""
    return {
        "completion": r.completion if r is not None else None,
        "stopped_at_word": r.stopped_at_word if r is not None else None,
        "words_total": r.words_total if r is not None else None,
        "words_read": r.words_read if r is not None else None,
    }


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
        rows = list(rows)
        readings = {
            r.research_id: r
            for r in (
                await db.execute(
                    select(ResearchReading).where(
                        ResearchReading.research_id.in_([x.research_id for x in rows])
                    )
                )
            ).scalars()
        }
        items = [
            {
                "research_id": str(row.research_id),
                "created_at": row.created_at.isoformat(),
                "language": row.language,
                "chunks": len(research_story.chunks_of(row)),
                "delete_after": _delete_after(row.created_at, days),
                # RB-63: how far the story was read (null for a record from before the count).
                **_reading(readings.get(row.research_id)),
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
        # RB-64: each take's word times ({source, duration_ms, words_total, words_read, words}).
        timings = await research_story.timings_of(db, row.research_id)
        for n, keys in research_story.chunks_of(row).items():
            text = None
            if "txt" in keys:
                try:
                    text = (await storage.get(keys["txt"])).decode("utf-8")
                except (OSError, KeyError, UnicodeDecodeError, SafeError):
                    text = None  # shown as unreadable; the audio may still play
            chunks.append({"n": n, "text": text, "audio": "wav" in keys, "timing": timings.get(n)})
        await _audit(db, who, "research.chunks_viewed", row, chunks=len(chunks))
        reading = _reading(await db.get(ResearchReading, row.research_id))
    response.headers["Cache-Control"] = "no-store"
    return {
        "research_id": str(row.research_id),
        "created_at": row.created_at.isoformat(),
        "language": row.language,
        "delete_after": _delete_after(row.created_at, days),
        **reading,
        "chunks": chunks,
    }


@router.get("/{research_id}/chunks/{n}")
async def research_chunk_audio(research_id: str, n: int, request: Request) -> Response:
    """The audio of one chunk (WAV); audited."""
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


def _batch_filter(body: dict[str, Any]) -> Any:
    """``research_ids`` (a list) or ``from``/``to`` (ISO days, both inclusive), never both."""
    ids, start, end = body.get("research_ids"), body.get("from"), body.get("to")
    bad = SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)
    if (ids is None) == (start is None and end is None):
        raise bad
    try:
        if ids is not None:
            if not isinstance(ids, list) or not 0 < len(ids) <= BATCH_MAX_RECORDS:
                raise bad
            return ResearchRecord.research_id.in_([uuid.UUID(str(i)) for i in ids])
        lo = dt.date.fromisoformat(str(start)) if start is not None else dt.date.min
        hi = dt.date.fromisoformat(str(end)) if end is not None else dt.date.max
    except ValueError:
        raise bad from None
    if lo > hi:
        raise bad
    return ResearchRecord.created_at.between(lo, hi)


def _zip_path(row: ResearchRecord, key: str) -> str:
    """``YYYY/MM/DD/<research id>/<the file's own path under the record>``."""
    rid = str(row.research_id)
    rest = key.split(f"/{rid}/", 1)[1] if f"/{rid}/" in key else key.rsplit("/", 1)[-1]
    return f"{row.created_at:%Y/%m/%d}/{rid}/{rest}"


@router.post("/download")
async def research_download(request: Request, body: Annotated[dict[str, Any], Body()]) -> Response:
    """One zip of the selected records' dated folders (audio, sentence texts, record files) and a
    ``manifest.json``; ``platform_operator`` only, audited with the research ids it carried."""
    who = await admin_principal(request, *READERS)
    where = _batch_filter(body)
    storage = services(request).storage
    async with tx(request) as db:
        rows = list(
            (
                await db.execute(
                    select(ResearchRecord)
                    .where(where, func.jsonb_array_length(ResearchRecord.object_keys) > 0)
                    .order_by(ResearchRecord.created_at, ResearchRecord.research_id)
                    .limit(BATCH_MAX_RECORDS + 1)
                )
            ).scalars()
        )
        if not rows:
            raise _missing()
        if len(rows) > BATCH_MAX_RECORDS:
            raise SafeError("too_many_records", "Bir seferde en çok 500 kayıt indirilir.", status_code=422)
        buf, total, manifest = io.BytesIO(), 0, []
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for row in rows:
                entry: dict[str, Any] = {
                    "research_id": str(row.research_id),
                    "created_at": row.created_at.isoformat(),
                    "language": row.language,
                    "files": [],
                    "missing": [],
                }
                for key in row.object_keys:
                    path = _zip_path(row, key)
                    try:
                        data = await storage.get(key)
                    except (OSError, KeyError, SafeError):
                        entry["missing"].append(path)
                        continue
                    total += len(data)
                    if total > BATCH_MAX_BYTES:
                        raise SafeError("batch_too_large", "Seçim tek arşiv için çok büyük.", status_code=422)
                    zf.writestr(path, data)
                    entry["files"].append(path)
                manifest.append(entry)
            zf.writestr(
                "manifest.json",
                json.dumps({"schema": MANIFEST_SCHEMA, "records": manifest}, ensure_ascii=False, indent=2),
            )
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="research.batch_downloaded",
            target_type="research_record",
            target_id="batch",
            details={
                "roles": sorted(who.roles),
                "records": len(rows),
                "research_ids": [str(r.research_id) for r in rows],
                "bytes": total,
            },
        )
    name = f"arastirma-{dt.date.today():%Y%m%d}.zip"
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{name}"'},
    )
