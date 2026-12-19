"""The research corpus as the ops "Araştırma" screen sees it: counts, per-record metadata, a consent check.

Records carry no session id, name or protocol number (research.py). This module only reads them:

- the listing shows per record its date, language, department, consent (terms) version, which
  anonymisation rules ran, the voice conversion outcome and the retention due date;
- the anonymised transcript and the voice-converted clips are read by the admin role
  ``platform_operator`` only (owner decision 2026-12-14: there is no separate researcher role), every
  view and play audited, and the transcript passes the anonymiser once more before it leaves;
- only keys of the known shapes are ever served: raw intake audio never lives under ``research/``,
  and any other object found there is reported as an error, never served.

Consent check. A research record cannot be joined to its consent (the withdrawal-code hashes are
domain-separated on purpose), so the check is per record and in aggregate:

- per record: a finished ``record.json`` with the consent terms version it was built under;
- in aggregate: there are never more records than sessions whose research consent is currently
  granted. More records than consents means some record lost its consent (withdrawn by a path that
  could not reach it, or written without one); the screen then lists no record and serves nothing
  until the operator and the data protection officer resolve it (fail closed).
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import consent
from onvizit_api.anonymise import anonymise
from onvizit_api.config import Settings
from onvizit_api.models import ConsentRecord, ResearchRecord
from onvizit_api.storage import ObjectStorage

#: A record still being built (the background job runs right after the answer) is not an error yet.
BUILD_GRACE = timedelta(days=1)
_ALLOWED_TAIL = re.compile(r"^(record\.json|audio/\d{3}\.mp3|passage/passage\.json|passage/audio\.mp3)$")
CLIP = re.compile(r"^(\d{1,3}|passage)$")


@dataclass
class Item:
    row: ResearchRecord
    record: dict[str, Any] | None = None
    errors: list[str] = field(default_factory=list)

    @property
    def research_id(self) -> str:
        return str(self.row.research_id)


def _tail(row: ResearchRecord, key: str) -> str | None:
    prefix = f"research/{row.research_id}/"
    return key[len(prefix) :] if key.startswith(prefix) else None


def audio_keys(row: ResearchRecord) -> list[str]:
    return sorted(k for k in row.object_keys if re.fullmatch(r"audio/\d{3}\.mp3", _tail(row, k) or ""))


def passage_audio_key(row: ResearchRecord) -> str | None:
    key = f"research/{row.research_id}/passage/audio.mp3"
    return key if key in row.object_keys else None


async def _read_json(storage: ObjectStorage, key: str) -> dict[str, Any] | None:
    try:
        body = json.loads(await storage.get(key))
    except (OSError, ValueError, KeyError):
        return None
    return body if isinstance(body, dict) else None


async def _load(storage: ObjectStorage, row: ResearchRecord, today: date) -> Item:
    item = Item(row)
    for key in row.object_keys:
        tail = _tail(row, key)
        if tail is None or not _ALLOWED_TAIL.match(tail):
            item.errors.append("unexpected_object")
            break
    record_key = f"research/{row.research_id}/record.json"
    if record_key not in row.object_keys:
        if row.created_at < today - BUILD_GRACE:
            item.errors.append("record_incomplete")
        return item
    item.record = await _read_json(storage, record_key)
    if item.record is None:
        item.errors.append("record_unreadable")
    elif not item.record.get("terms_version"):
        item.errors.append("consent_version_missing")
    return item


async def active_research_consents(db: AsyncSession) -> int:
    """Sessions whose latest research ledger entry is a grant (the grant carries the withdrawal code)."""
    rows = await db.execute(
        select(ConsentRecord.session_id, ConsentRecord.action)
        .where(ConsentRecord.scope == consent.RESEARCH)
        .order_by(ConsentRecord.id)
    )
    latest: dict[uuid.UUID, str] = {}
    for session_id, action in rows:
        latest[session_id] = action
    return sum(1 for a in latest.values() if a == "granted")


def _due(row: ResearchRecord, settings: Settings) -> str | None:
    days = settings.research_retention_days
    return (row.created_at + timedelta(days=days)).isoformat() if days else None


def _voice(record: dict[str, Any]) -> str:
    anon = record.get("anonymisation") or {}
    if anon.get("voice"):
        return str(anon["voice"])
    audio = record.get("audio")
    if isinstance(audio, dict):
        return str(audio.get("omitted") or "unknown")
    return "converted" if audio else "unknown"


def _item_view(item: Item, settings: Settings) -> dict[str, Any]:
    record = item.record or {}
    anon = record.get("anonymisation") or {}
    return {
        "research_id": item.research_id,
        "created_at": item.row.created_at.isoformat(),
        "language": item.row.language,
        "department": record.get("department"),
        "terms_version": record.get("terms_version"),
        "status": "complete" if item.record is not None else "building",
        "anonymisation": {
            # None: built before the anonymiser recorded its rules (not "nothing was redacted")
            "version": anon.get("version"),
            "text_redactions": anon.get("text_redactions"),
            "voice": _voice(record) if item.record is not None else None,
        },
        "audio_clips": len(audio_keys(item.row)),
        "passage": passage_audio_key(item.row) is not None,
        "retention_due": _due(item.row, settings),
    }


def _counts(values: list[Any], key: str) -> list[dict[str, Any]]:
    return [{key: v, "count": n} for v, n in sorted(Counter(values).items(), key=lambda kv: str(kv[0]))]


@dataclass
class Corpus:
    items: list[Item]
    active_consents: int
    errors: list[dict[str, Any]]

    @property
    def blocked(self) -> bool:
        return any(e["code"] == "consent_count_mismatch" for e in self.errors)


async def load(db: AsyncSession, storage: ObjectStorage, today: date) -> Corpus:
    rows = list(
        (await db.execute(select(ResearchRecord).order_by(ResearchRecord.created_at.desc()))).scalars()
    )
    items = [await _load(storage, r, today) for r in rows]
    active = await active_research_consents(db)
    errors = [{"code": c, "research_id": i.research_id} for i in items for c in i.errors]
    if len(rows) > active:
        errors.insert(0, {"code": "consent_count_mismatch", "records": len(rows), "active_consents": active})
    return Corpus(items, active, errors)


def overdue(corpus: Corpus, settings: Settings, today: date) -> list[dict[str, Any]]:
    days = settings.research_retention_days
    if not days:
        return []
    cutoff = today - timedelta(days=days)
    return [
        {"code": "retention_overdue", "research_id": i.research_id}
        for i in corpus.items
        if i.row.created_at < cutoff
    ]


def view(corpus: Corpus, settings: Settings, today: date) -> dict[str, Any]:
    errors = corpus.errors + overdue(corpus, settings, today)
    shown = [] if corpus.blocked else [i for i in corpus.items if not i.errors]
    rows = [i.row for i in corpus.items]
    return {
        "research_available": settings.research_available,
        "ethics_approval_ref_set": bool(settings.ethics_approval_ref),
        "retention_days": settings.research_retention_days,
        "batch_max_records": settings.research_batch_max_records,
        "active_consents": corpus.active_consents,
        "totals": {
            "records": len(rows),
            "with_audio": sum(1 for r in rows if audio_keys(r)),
            "with_passage": sum(1 for r in rows if passage_audio_key(r)),
        },
        "by_day": [
            {"day": d.isoformat(), "count": n} for d, n in sorted(Counter(r.created_at for r in rows).items())
        ],
        "by_language": _counts([r.language for r in rows], "language"),
        "by_department": _counts([(i.record or {}).get("department") for i in corpus.items], "department"),
        "items": [_item_view(i, settings) for i in shown],
        "errors": errors,
    }


def readable(corpus: Corpus, research_id: uuid.UUID) -> Item | None | bool:
    """The item; None when unknown; False when it exists but may not be shown (consent unverified)."""
    item = next((i for i in corpus.items if i.row.research_id == research_id), None)
    if item is None:
        return None
    if corpus.blocked or item.errors or item.record is None:
        return False
    return item


def transcript(item: Item) -> dict[str, Any]:
    """The anonymised transcript, passed through the anonymiser once more (pattern rules only)."""
    record = item.record or {}
    t = record.get("transcript") or {}
    summary = record.get("summary_text_tr") if "summary_text_tr" in record else record.get("summary_text")
    return {
        "research_id": item.research_id,
        "language": item.row.language,
        "narrative": [anonymise(str(n)) for n in t.get("narrative") or []],
        "free_text_answers": {
            str(k): anonymise(str(v)) for k, v in (t.get("free_text_answers") or {}).items()
        },
        "summary_text": anonymise(str(summary)) if summary else None,
    }


def clip_key(item: Item, clip: str) -> tuple[str, str] | None:
    """(object key, clip label) of a voice-converted clip, or None."""
    if clip == "passage":
        key = passage_audio_key(item.row)
        return (key, "passage") if key else None
    if not clip.isdigit():
        return None
    label = f"{int(clip):03d}"
    key = f"research/{item.row.research_id}/audio/{label}.mp3"
    return (key, label) if key in item.row.object_keys else None
