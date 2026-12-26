"""Clip kits: Viva's clips for wording changed in the panel, made on a connected machine (the pod has no
internet, so it can never call the voice or lip-sync provider itself).

1. A changed line is spoken live at once (no clip is offered for it, ``Catalogue.clip_offered``), so nothing
   breaks; the panel marks it "Klip güncel değil" and counts it in the alerts.
2. :func:`build_request` exports a small clip request: the line ids (clip keys), the signed or approved text
   and its spoken form, and the voice and lip-sync settings the shipped clips were made with. No patient data.
3. ``scripts/media/render-clip-requests.py`` renders it on a connected machine (dry run and quote first, no
   spend without ``--confirm``) and writes a media delta.
4. :func:`import_delta` checks the delta against the request it answers (every line asked for, its wording
   unchanged since, the hash of every file) and stores each clip and video where a render on the pod would put
   them; the line becomes "Klip güncel".

Every export and import is a write-once ``clip_kit`` row and an audit row (ids, counts and hashes only).

Two more requests travel the same way (owner decision of 2026-12-25, v1.0.0, behind
``ONVIZIT_MEDIA_BANNERS``): ``lipsync`` asks for the lip-sync videos of the en/ar/ru lines that have none of
their own (the booth shows the Turkish line's video with that language's voice until they come), and
``video_upgrade`` asks for the lip-synced videos made below the video quality set in the panel to be made
again at it. :func:`media_gaps` counts both; nothing is sent anywhere from the pod.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import uuid
from collections import Counter
from collections.abc import Mapping
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols.expression import expression_for
from onvizit_protocols.mascot_states import video_eligible
from onvizit_protocols.overlay import parse_key
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.catalogue import VIDEO, Catalogue, Media, acting_role, line_source, load_media, shipped_clips
from onvizit_api.ids import uuid7
from onvizit_api.media import MEDIA_ROLES, MediaBackend, _store_asset, below
from onvizit_api.models import ClipKit, MediaJob
from onvizit_api.question_admin import outdated_lines

REQUEST_FORMAT = "onvizit.clip-request"
DELTA_FORMAT = "onvizit.media-delta"
VERSION = 1
MAX_LINES = 200
MAX_FILE_BYTES = 3_000_000
#: How the shipped lip-sync videos were made (docs/ops/question-catalogue.md, owner decisions 93, 112).
LIP_SYNC = {
    "provider": "higgsfield",
    "model": "sync_so",
    "sync_mode": "bounce",
    "tail_ms": 300,
    "strip_audio": True,
}
PLAYBACK_FORMAT = "mp3_44100_128"
#: What a clip request asks for: the outdated lines (P3), the missing lip-sync videos, or better videos.
PURPOSES = ("outdated", "lipsync", "video_upgrade")
#: The languages whose lines borrow the Turkish line's video while they have none of their own.
LIPSYNC_LANGUAGES = ("en", "ar", "ru")
#: How many lines each banner lists (the counts are whole).
LISTED = 50


def invalid(code: str, message: str, **ids: str) -> SafeError:
    return SafeError(code, message, status_code=422, ids=ids or None)


def canonical_bytes(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def voice_settings(manifest: str) -> dict[str, Any]:
    """Viva's cloud voice as the shipped clips were made: the most common voice, model and settings."""
    entries = [
        e
        for e in shipped_clips(manifest).values()
        if isinstance(e, Mapping) and e.get("speaker") == "viva" and e.get("provider") == "cloud"
    ]
    found = Counter(
        (
            str(e.get("voice_id") or ""),
            str(e.get("model_id") or ""),
            json.dumps(e.get("voice_settings") or {}, sort_keys=True),
            str(e.get("settings_sha") or ""),
        )
        for e in entries
    )
    base = {"speaker": "viva", "provider": "elevenlabs", "output_format": PLAYBACK_FORMAT}
    if not found:
        return {**base, "voice_id": None, "model_id": None, "voice_settings": {}, "settings_sha": None}
    (voice_id, model_id, settings, settings_sha), _ = found.most_common(1)[0]
    return {
        **base,
        "voice_id": voice_id,
        "model_id": model_id,
        "voice_settings": json.loads(settings),
        "settings_sha": settings_sha,
    }


async def _audit(db: AsyncSession, actor: Principal, action: str, kit_id: Any, **details: Any) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type="clip_kit",
        target_id=str(kit_id),
        details={**details, "assertion": actor.assertion()},
    )


def media_gaps(cat: Catalogue, media: Media, video_quality: str, listed: int = LISTED) -> dict[str, Any]:
    """The two media banners: per en/ar/ru, the lines that can have a lip-sync video and have none of their
    own (``fallback``: of those, the ones whose Turkish line has a video the booth shows meanwhile), and the
    lip-synced videos made below ``video_quality`` (with their count per language). One entry per distinct
    wording; ids, labels, counts. Every count is read from the catalogue and ``media`` (the media manifest
    and the clips made since), never set by hand: the pending media banner lists the same numbers."""
    missing: dict[str, list[dict[str, Any]]] = {x: [] for x in LIPSYNC_LANGUAGES if x in cat.languages()}
    fallback = dict.fromkeys(missing, 0)
    upgrade: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    # The Turkish lines still waiting (the pending media banner): no lip-sync video of their own (lines that
    # can have one), and no voice clip at all (the booth says them live meanwhile). Distinct wordings.
    tr_video: set[str] = set()
    tr_clarify: set[str] = (
        set()
    )  # of those, the clarify templates (C-MOTION's tier B; the rest are questions)
    tr_voice: set[str] = set()
    for dep in cat.departments():
        pack = cat.pack(dep)
        tr = cat.texts(dep, "tr")
        for language in ["tr", *missing]:
            for key, (_signed, active) in cat.texts(dep, language).items():
                parsed = parse_key(key)
                if parsed is None or parsed.item_id not in pack.items:
                    continue
                item = pack.items[parsed.item_id]
                state = media.video_of(active, line_source(item, parsed))
                line = {
                    "department": dep,
                    "language": language,
                    "key": key,
                    "line_id": active.sha256,
                    "label": item.label_tr,
                    "red_flag": item.red_flag,
                }
                if language == "tr":
                    if not media.has_voice(active.sha256):
                        tr_voice.add(active.sha256)
                    if state["state"] == "plate" and state.get("eligible"):
                        tr_video.add(active.sha256)
                        if parsed.field == "clarify":
                            tr_clarify.add(active.sha256)
                if state["state"] == "lip_sync":
                    if below(VIDEO, state.get("quality"), video_quality) and ("u", active.sha256) not in seen:
                        seen.add(("u", active.sha256))
                        upgrade.append({**line, "quality": state.get("quality")})
                    continue
                if language == "tr" or state["state"] != "plate" or not state.get("eligible"):
                    continue
                if ("m", active.sha256) in seen:
                    continue
                seen.add(("m", active.sha256))
                turkish = tr.get(key)
                borrowed = bool(turkish and media.has_video(turkish[1].sha256))
                fallback[language] += borrowed
                missing[language].append({**line, "fallback": borrowed})
    return {
        "lipsync": {
            "languages": [
                {"language": x, "missing": len(missing[x]), "fallback": fallback[x]} for x in missing
            ],
            "count": sum(len(v) for v in missing.values()),
            "lines": [x for v in missing.values() for x in v][:listed],
        },
        "turkish": {
            "video_missing": len(tr_video),
            "video_clarify": len(tr_clarify),
            "voice_missing": len(tr_voice),
        },
        "upgrade": {
            "quality": video_quality,
            "count": len(upgrade),
            # The re-renders per language (tr first), for the pending media banner; zeros left out.
            "languages": [
                {"language": x, "count": n}
                for x in ["tr", *LIPSYNC_LANGUAGES]
                if (n := sum(1 for u in upgrade if u["language"] == x))
            ],
            "lines": upgrade[:listed],
        },
    }


def _gap_lines(
    cat: Catalogue, media: Media, purpose: str, video_quality: str, languages: list[str] | None
) -> list[dict[str, Any]]:
    """The lines a ``lipsync`` or ``video_upgrade`` request asks for (the caller caps them at MAX_LINES)."""
    gaps = media_gaps(cat, media, video_quality, listed=MAX_LINES * 4)
    if purpose == "video_upgrade":
        return list(gaps["upgrade"]["lines"])
    return [x for x in gaps["lipsync"]["lines"] if languages is None or x["language"] in languages]


async def build_request(
    db: AsyncSession,
    cat: Catalogue,
    actor: Principal,
    *,
    only: list[str] | None = None,
    purpose: str = "outdated",
    languages: list[str] | None = None,
    video_quality: str | None = None,
) -> dict[str, Any]:
    """The clip request for every outdated line (or the ``only`` ones, as ``department/language/key``).
    ``lipsync``: the en/ar/ru lines without a lip-sync video of their own (``languages`` narrows it);
    ``video_upgrade``: the videos made below ``video_quality``. Both ask for a video for every line."""
    role = acting_role(actor, MEDIA_ROLES)
    if purpose not in PURPOSES:
        raise invalid("invalid_purpose", "Böyle bir talep türü yok.")
    media = await load_media(db, cat.manifest)
    if purpose == "outdated":
        found = await outdated_lines(db, cat, media)
    else:
        found = _gap_lines(cat, media, purpose, video_quality or "720", languages)
    if only:
        wanted = set(only)
        found = [x for x in found if f"{x['department']}/{x['language']}/{x['key']}" in wanted]
    if not found:
        if purpose == "outdated":
            raise SafeError("nothing_outdated", "Klibi güncel olmayan satır yok.", status_code=409)
        raise SafeError("nothing_requested", "Talep edilecek video yok.", status_code=409)
    found = found[:MAX_LINES]
    lines = []
    for x in found:
        signed, active = cat.texts(x["department"], x["language"])[x["key"]]
        parsed = parse_key(x["key"])
        assert parsed is not None  # noqa: S101 - outdated_lines checked it
        source = line_source(cat.pack(x["department"]).items[parsed.item_id], parsed)
        plate = media.video_of(active, source).get("plate") or f"speaking.{expression_for(source)}"
        asks_video = purpose != "outdated" or x["language"] == "tr"
        lines.append(
            {
                "line_id": active.sha256,
                "department": x["department"],
                "language": x["language"],
                "key": x["key"],
                "text": active.text,
                "spoken": active.spoken,
                "expression": plate.split(".", 1)[-1],
                "video": bool(video_eligible(source) and asks_video),
            }
        )
    request_id = uuid7()
    body: dict[str, Any] = {
        "format": REQUEST_FORMAT,
        "version": VERSION,
        "request_id": str(request_id),
        "created_at": iso(utcnow()),
        "voice": voice_settings(cat.manifest),
        "video": dict(LIP_SYNC),
        "lines": lines,
    }
    if purpose != "outdated":
        body["purpose"] = purpose
        if purpose == "video_upgrade":
            body["video"]["quality"] = video_quality
    digest = hashlib.sha256(canonical_bytes(body)).hexdigest()
    ids = [
        {k: line[k] for k in ("line_id", "department", "language", "key", "video", "expression")}
        for line in lines
    ]
    db.add(
        ClipKit(
            id=request_id,
            direction="export",
            file_sha256=digest,
            request_id=request_id,
            lines=len(lines),
            accepted=0,
            details={
                "lines": ids,
                "characters": sum(len(x["spoken"]) for x in lines),
                **({"purpose": purpose} if purpose != "outdated" else {}),
            },
            actor_sub=actor.sub,
            actor_role=role,
            created_at=utcnow(),
        )
    )
    await db.flush()
    await _audit(
        db,
        actor,
        "question_admin.clip_request_exported",
        request_id,
        role=role,
        lines=len(lines),
        file_sha256=digest,
        purpose=purpose,
    )
    return body


def _decode(item: Mapping[str, Any]) -> tuple[bytes | None, str | None]:
    """The file of one delta item, or the reason it is refused."""
    raw = item.get("data_b64")
    if not isinstance(raw, str):
        return None, "bad_file"
    try:
        data = base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError):
        return None, "bad_file"
    if not data or len(data) > MAX_FILE_BYTES:
        return None, "bad_file"
    if hashlib.sha256(data).hexdigest() != item.get("sha256"):
        return None, "hash_mismatch"
    kind = item.get("kind")
    if kind == "voice" and not (data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")):
        return None, "not_mp3"
    if kind == "video" and data[4:8] != b"ftyp":
        return None, "not_mp4"
    return data, None


async def import_delta(
    db: AsyncSession, cat: Catalogue, backend: MediaBackend, actor: Principal, delta: Mapping[str, Any]
) -> dict[str, Any]:
    """Check a media delta and store what passes. Each item is accepted or refused with a closed reason; the
    lines whose clips all arrived become current."""
    role = acting_role(actor, MEDIA_ROLES)
    if delta.get("format") != DELTA_FORMAT or delta.get("version") != VERSION:
        raise invalid("invalid_delta", "Bu dosya bir medya paketi değil.")
    items = delta.get("items")
    if not isinstance(items, list) or not items or len(items) > 2 * MAX_LINES:
        raise invalid("invalid_delta", "Medya paketinde öğe yok.")
    request = await db.get(ClipKit, _uuid(delta.get("request_id")))
    if request is None or request.direction != "export":
        raise invalid("unknown_request", "Bu paket bu kurulumun bir klip talebine ait değil.")
    asked = {x["line_id"]: x for x in request.details.get("lines", [])}
    active: dict[str, str] = {}
    for x in asked.values():
        texts = cat.texts(x["department"], x["language"]) if cat.registry.has(x["department"]) else {}
        pair = texts.get(x["key"])
        if pair is not None:
            active[x["line_id"]] = pair[1].sha256
    results: list[dict[str, Any]] = []
    todo: list[tuple[dict[str, Any], Mapping[str, Any]]] = []
    ordered = sorted(items, key=lambda i: 0 if isinstance(i, Mapping) and i.get("kind") == "voice" else 1)
    for item in ordered:
        if not isinstance(item, Mapping) or item.get("kind") not in ("voice", "video"):
            results.append(
                {"line_id": None, "kind": None, "key": None, "department": None, "reason": "bad_item"}
            )
            continue
        line_id, kind = str(item.get("line_id", "")), str(item["kind"])
        line = asked.get(line_id)
        reason = None
        if line is None:
            reason = "not_requested"
        elif active.get(line_id) != line_id:
            reason = "text_changed"  # the wording was changed again since the request: the clip is stale
        else:
            reason = _decode(item)[1]
        result = {
            "line_id": line_id,
            "kind": kind,
            "key": line["key"] if line else None,
            "department": line["department"] if line else None,
            "reason": reason,
        }
        results.append(result)
        if reason is None and line is not None:
            todo.append((result, item))
    now = utcnow()
    jobs: dict[str, MediaJob] = {}
    for kind in sorted({r["kind"] for r, _ in todo}):
        mine = [r for r, _ in todo if r["kind"] == kind]
        jobs[kind] = MediaJob(
            id=uuid7(),
            kind=kind,
            provider="cloud",  # made by the cloud providers, on the connected machine
            paid=False,  # spent there, never against the pod's daily cap
            status="running",
            items=[
                {"key": r["key"], "clip_sha256": r["line_id"], "status": "queued", "reason": None}
                for r in mine
            ],
            item_count=len(mine),
            characters=0,
            requested_by=actor.sub,
            requested_role=role,
            created_at=now,
            started_at=now,
            quality="standard" if kind == "voice" else "720",
        )
        db.add(jobs[kind])
    await db.flush()
    for result, item in todo:
        line = asked[result["line_id"]]
        job = jobs[result["kind"]]
        stored = await backend.store(
            result["kind"],
            result["line_id"],
            language=line["language"],
            data_b64=item["data_b64"],
            fingerprint=str(item.get("fingerprint") or ""),
            duration_ms=int(item.get("duration_ms") or 0),
            expression=line.get("expression", "neutral"),
        )
        if stored.ok:
            await _store_asset(
                db, job, {"clip_sha256": result["line_id"], "language": line["language"]}, stored
            )
        else:
            result["reason"] = stored.reason or "bad_response"
    for kind, job in jobs.items():
        mine = [r for r, _ in todo if r["kind"] == kind]
        job.done_count = sum(r["reason"] is None for r in mine)
        job.failed_count = len(mine) - job.done_count
        job.items = [
            {
                "key": r["key"],
                "clip_sha256": r["line_id"],
                "status": "failed" if r["reason"] else "done",
                "reason": r["reason"],
            }
            for r in mine
        ]
        job.status = "done" if job.done_count else "failed"
        job.failure_reason = None if job.done_count else (mine[0]["reason"] or "internal")
        job.finished_at = utcnow()
    for r in results:
        r["status"] = "accepted" if r["reason"] is None else "refused"
    accepted = sum(r["status"] == "accepted" for r in results)
    meta = {k: v for k, v in delta.items() if k != "items"}
    meta["items"] = [{k: v for k, v in i.items() if k != "data_b64"} for i in items if isinstance(i, Mapping)]
    digest = hashlib.sha256(canonical_bytes(meta)).hexdigest()
    kit = ClipKit(
        id=uuid7(),
        direction="import",
        file_sha256=digest,
        request_id=request.id,
        lines=len(results),
        accepted=accepted,
        details={"results": [{k: r[k] for k in ("line_id", "kind", "status", "reason")} for r in results]},
        actor_sub=actor.sub,
        actor_role=role,
        created_at=utcnow(),
    )
    db.add(kit)
    await db.flush()
    await _audit(
        db,
        actor,
        "question_admin.media_delta_imported",
        kit.id,
        role=role,
        request_id=str(request.id),
        accepted=accepted,
        refused=len(results) - accepted,
        file_sha256=digest,
    )
    await cat.refresh(db)
    return {
        "kit_id": str(kit.id),
        "accepted": accepted,
        "refused": len(results) - accepted,
        "results": results,
    }


def _uuid(value: Any) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return uuid.UUID(int=0)


async def kits_view(db: AsyncSession, limit: int = 20) -> list[dict[str, Any]]:
    rows = (await db.execute(select(ClipKit).order_by(ClipKit.created_at.desc()).limit(limit))).scalars()
    return [
        {
            "id": str(r.id),
            "direction": r.direction,
            "request_id": str(r.request_id) if r.request_id else None,
            "lines": r.lines,
            "accepted": r.accepted,
            "file_sha256": r.file_sha256,
            "role": r.actor_role,
            "at": iso(r.created_at),
        }
        for r in rows
    ]
