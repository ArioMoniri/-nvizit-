"""The question catalogue of the admin panel (owner decision 72, RB-45).

For every department: its questions, each wording in every offered language, the voice clip and video of
each wording, and the follow-ups. The signed packs are read, never written. A wording changed in the
panel is a draft in ``question_overlay_draft``; it reaches a patient only after an approval by the
clinical-approver role, recorded write-once in ``question_overlay_signoff`` and loaded into the pack
registry as an overlay (``onvizit_protocols.overlay``: wording only). A rollback is one more write-once
row; the signed text is then used again.

Audit rows carry ids, roles and hashes, never wording. Nothing here reads or writes patient data.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols.dsl import Predicate
from onvizit_protocols.expression import LineSource, expression_for
from onvizit_protocols.i18n import LANGUAGES, LocalClip, localized_clip
from onvizit_protocols.mascot_states import video_eligible
from onvizit_protocols.overlay import Overlay, OverlayKey, editable_keys, parse_key, text_sha256
from onvizit_protocols.revision import SignedRevision, StructureChanges
from onvizit_protocols.voices import Provenance
from onvizit_protocols.wording_check import wording_problems
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit
from onvizit_api.auth import Principal, forbidden
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.ids import uuid7
from onvizit_api.models import MediaAsset, QuestionOverlayDraft, QuestionOverlaySignoff, StructureSignoff

logger = logging.getLogger("onvizit.catalogue")

LOCK = "question_catalogue"
#: Who may write a draft, who may approve or roll back, who may switch live follow-ups for a question.
EDIT_ROLES = ("content_author", "platform_operator")
APPROVE_ROLES = ("clinical_approver",)
SWITCH_ROLES = ("clinical_approver", "platform_operator")
FILTERS = ("stale_media", "drafts_pending", "no_video", "no_voice", "red_flag")
VOICE, VIDEO = "voice", "video"
FOLLOWUP_BLOCK_KEY = "followup.blocked_items"


def unavailable() -> SafeError:
    return SafeError("catalogue_unavailable", "Soru kataloğu bu kurulumda kullanılamıyor.", status_code=503)


def not_found(code: str, message: str) -> SafeError:
    return SafeError(code, message, status_code=404)


def conflict(code: str, message: str) -> SafeError:
    return SafeError(code, message, status_code=409)


def acting_role(actor: Principal, allowed: Iterable[str]) -> str:
    """The role under which ``actor`` may do this (the first of ``allowed`` they hold), for the record."""
    for role in allowed:
        if role in actor.roles:
            return role
    raise forbidden()


def text_ref(department: str, language: str, key: str) -> str:
    """What an audit row names a wording by: ids only, at most 128 characters."""
    return f"{department}/{language}/{key}"[:128]


# --- what is rendered -----------------------------------------------------------------------------------


@cache
def shipped_clips(manifest: str) -> Mapping[str, Mapping[str, Any]]:
    """The clip manifest shipped with the bundle (``content/clips/manifest.json``): clip key → entry."""
    if not manifest:
        return {}
    try:
        found = json.loads(Path(manifest).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        logger.warning("clips_manifest_unreadable")
        return {}
    return found if isinstance(found, dict) else {}


#: The installed media pack's video index, next to its clip manifest (``onvizit_ctl.media``: the pack's
#: ``line_videos.json``, ``{"lines": {<clip key>: {"video_sha256", "audio_sha256", ...}}}``).
LINE_VIDEOS = "line_videos.json"


@cache
def shipped_videos(manifest: str) -> Mapping[str, Mapping[str, Any]]:
    """The lip-synced line videos of the installed media pack: clip key → index entry. Empty when the clip
    manifest is the release's own (a pack brings the videos) or the index cannot be read. The booth plays
    these videos (served at /media/mascot/lines), so a line they cover is neither missing nor planned."""
    if not manifest:
        return {}
    path = Path(manifest).with_name(LINE_VIDEOS)
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.warning("line_videos_unreadable")
        return {}
    lines = found.get("lines") if isinstance(found, dict) else None
    return {k: v for k, v in lines.items() if isinstance(v, dict)} if isinstance(lines, dict) else {}


def _shipped_quality(master: Any) -> str | None:
    """The quality of a shipped clip's master (owner decision 110); None when it has none."""
    if not isinstance(master, dict):
        return None
    fmt = str(master.get("format", ""))
    if fmt.startswith(("pcm_", "wav_")):
        return "studio"
    return "high" if (master.get("bitrate") or 0) > 128_000 else "standard"


@dataclass(frozen=True)
class Media:
    """Every clip and video the catalogue knows of, by the clip key of the text it was rendered from."""

    shipped: Mapping[str, Mapping[str, Any]]
    voice: Mapping[str, MediaAsset]
    video: Mapping[str, MediaAsset]
    #: The installed media pack's line videos (:func:`shipped_videos`), by clip key.
    shipped_video: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)

    def has_video(self, clip_sha256: str) -> bool:
        return clip_sha256 in self.video or clip_sha256 in self.shipped_video

    def has_voice(self, clip_sha256: str) -> bool:
        return clip_sha256 in self.voice or clip_sha256 in self.shipped

    def voice_of(self, active: LocalClip, signed: LocalClip) -> dict[str, Any]:
        """The clip of the active wording. ``stale``: only audio of other wording of this text exists,
        so nothing rendered matches the text hash any more."""
        asset = self.voice.get(active.sha256)
        if asset is not None:
            return {
                "state": "ready",
                "source": "regenerated",
                # Owner decisions 103, 104: whose voice it is (an on-prem clip is Vela's, never Viva's).
                "speaker": Provenance.of_asset(asset.provider, asset.fingerprint).speaker,
                "provider": asset.provider,
                "fingerprint": asset.fingerprint,
                "bytes": asset.bytes,
                "duration_ms": asset.duration_ms,
                "rendered_at": iso(asset.rendered_at),
                "clip_sha256": active.sha256,
                # Owner decision 110: the quality its master was made at (None: before it was recorded).
                "quality": asset.quality,
                "master": asset.master,
            }
        entry = self.shipped.get(active.sha256)
        if entry is not None:
            known = Provenance.of_entry(entry)
            return {
                "state": "ready",
                "source": "shipped",
                "speaker": known.speaker,
                "provider": known.provider,
                "fingerprint": entry.get("settings_sha"),
                "bytes": entry.get("bytes"),
                "duration_ms": None,
                "rendered_at": None,
                "clip_sha256": active.sha256,
                "quality": _shipped_quality(entry.get("master")),
                "master": entry.get("master"),
            }
        stale = active.sha256 != signed.sha256 and self.has_voice(signed.sha256)
        # No clip of this wording: the booth has Vela say it live, in the on-prem voice.
        return {"state": "stale" if stale else "missing", "speaker": "vela", "clip_sha256": active.sha256}

    def is_vivas(self, active: LocalClip, signed: LocalClip) -> bool:
        """The wording has a clip in the host's own cloud voice (else, with the cloud off, it is Vela's)."""
        voice = self.voice_of(active, signed)
        return voice["state"] == "ready" and voice["speaker"] == "viva"

    def audio_of(self, clip_sha256: str) -> str | None:
        """The hash of the clip the booth plays for this key (the pod's regenerated one first)."""
        asset = self.voice.get(clip_sha256)
        if asset is not None:
            return asset.audio_sha256
        entry = self.shipped.get(clip_sha256)
        return entry.get("audio_sha256") if entry is not None else None

    def video_of(self, active: LocalClip, source: LineSource) -> dict[str, Any]:
        """The lip-synced video of the active wording when one exists; else the generic plate the booth
        plays for the line (the speaking pose of its expression). ``redo`` (owner decision 110): the video
        was lip-synced to a clip since regenerated, so it no longer matches ("video yeniden gerekli"); the
        booth plays it no more and shows the listening pose for the line."""
        asset = self.video.get(active.sha256)
        if asset is not None:
            now = self.audio_of(active.sha256)
            redo = bool(asset.audio_sha256 and now and asset.audio_sha256 != now)
            return {
                "state": "redo" if redo else "lip_sync",
                "quality": asset.quality,
                "master": asset.master,
                "provider": asset.provider,
                "bytes": asset.bytes,
                "duration_ms": asset.duration_ms,
                "rendered_at": iso(asset.rendered_at),
                "clip_sha256": active.sha256,
            }
        entry = self.shipped_video.get(active.sha256)
        if entry is not None:
            now = self.audio_of(active.sha256)
            made_from = entry.get("audio_sha256")
            redo = bool(made_from and now and made_from != now)
            return {
                "state": "redo" if redo else "lip_sync",
                "source": "shipped",
                "quality": entry.get("quality")
                if entry.get("quality") in ("720", "1080", "original")
                else None,
                "master": entry.get("master"),
                "provider": "pack",
                "bytes": entry.get("bytes"),
                "duration_ms": entry.get("duration_ms"),
                "rendered_at": None,
                "clip_sha256": active.sha256,
            }
        return {
            "state": "plate",
            "plate": f"speaking.{expression_for(source)}",
            "eligible": video_eligible(source),
            "clip_sha256": active.sha256,
        }


async def load_media(db: AsyncSession, manifest: str) -> Media:
    voice: dict[str, MediaAsset] = {}
    video: dict[str, MediaAsset] = {}
    for asset in (await db.execute(select(MediaAsset))).scalars():
        (voice if asset.kind == VOICE else video)[asset.clip_sha256] = asset
    return Media(shipped_clips(manifest), voice, video, shipped_videos(manifest))


# --- overlays in the database ---------------------------------------------------------------------------


async def latest_signoffs(db: AsyncSession, department: str | None = None) -> list[QuestionOverlaySignoff]:
    """The last sign-off row of every wording (an approval or a rollback)."""
    row = QuestionOverlaySignoff
    last = select(func.max(row.id)).group_by(row.department, row.language, row.item_key)
    query = select(row).where(row.id.in_(last)).order_by(row.department, row.language, row.item_key)
    if department is not None:
        query = query.where(row.department == department)
    return list((await db.execute(query)).scalars())


def as_overlay(row: QuestionOverlaySignoff) -> Overlay | None:
    """The wording a text runs on from this row on: an approval's, or the previous signed wording a rollback
    went back to. None: the signed pack text."""
    if row.text is None:
        return None
    return Overlay(row.department, row.language, row.item_key, row.signed_text_sha256, row.text)


async def latest_structures(db: AsyncSession) -> list[StructureSignoff]:
    """The last structure sign-off row of every department (a signed revision or a rollback)."""
    row = StructureSignoff
    last = select(func.max(row.id)).group_by(row.department)
    return list((await db.execute(select(row).where(row.id.in_(last)).order_by(row.department))).scalars())


def as_revision(row: StructureSignoff) -> SignedRevision:
    changes = StructureChanges.model_validate(row.changes)
    return SignedRevision(row.department, row.base_pack_hash, changes, row.approved_sha256)


class Catalogue:
    """The catalogue's link to the running service: it hands the approved overlays to the pack registry
    and tells the booth which clip keys were rendered on this pod."""

    def __init__(self, registry: Any, sessionmaker: async_sessionmaker[AsyncSession], manifest: str) -> None:
        self.registry = registry
        self.sessionmaker = sessionmaker
        self.manifest = manifest
        #: Clip keys of the approved overlay wordings. A clip is offered for one only when rendered.
        self.overlay_clips: frozenset[str] = frozenset()
        #: Clip keys of the voice clips rendered on this pod.
        self.rendered: frozenset[str] = frozenset()
        #: Owner decision 103: clip key → (provider, voice fingerprint, rendered at) of each voice clip
        #: rendered on this pod, so the booth knows whose voice it is (``onvizit_api.voice_identity``).
        self.voice_assets: dict[str, tuple[str, str, Any]] = {}

    @property
    def enabled(self) -> bool:
        """Only a real pack registry can take overlays; without one every catalogue route answers 503."""
        return all(hasattr(self.registry, name) for name in ("set_overlays", "signed_localized", "pack"))

    def require(self) -> None:
        if not self.enabled:
            raise unavailable()

    async def refresh(self, db: AsyncSession | None = None) -> None:
        """Load the approved overlays into the registry, and the keys rendered here. Called at start,
        after every approval and rollback, and after every finished regeneration."""
        if not self.enabled:
            return
        if db is None:
            async with self.sessionmaker() as own, own.begin():
                await self.refresh(own)
            return
        if hasattr(self.registry, "set_revisions"):
            self.registry.set_revisions([as_revision(r) for r in await latest_structures(db)])
        rows = [row for row in await latest_signoffs(db) if row.text is not None]
        self.registry.set_overlays([o for o in map(as_overlay, rows) if o is not None])
        self.overlay_clips = frozenset(r.clip_sha256 for r in rows if r.clip_sha256)
        rows = select(
            MediaAsset.clip_sha256, MediaAsset.provider, MediaAsset.fingerprint, MediaAsset.rendered_at
        ).where(MediaAsset.kind == VOICE)
        self.voice_assets = {sha: (p, f, at) for sha, p, f, at in (await db.execute(rows)).all()}
        self.rendered = frozenset(self.voice_assets)

    async def keep_fresh(
        self, interval_s: float = 15.0, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    ) -> None:
        """Reload on a timer, so an approval or a rollback made through another process of the service
        reaches this one within ``interval_s``. A failed reload keeps what is loaded."""
        while True:
            await sleep(interval_s)
            try:
                await self.refresh()
            except Exception as exc:  # noqa: BLE001 - the loop must outlive a database hiccup
                logger.warning("catalogue_refresh_failed", extra={"error_type": type(exc).__name__})

    def clip_offered(self, clip_sha256: str, shipped: bool) -> bool:
        """Whether the booth may be given a clip URL for this key. An overlay wording has no shipped
        clip: it is offered only once rendered on this pod, otherwise the line goes to live speech."""
        if clip_sha256 in self.rendered:
            return True
        return shipped and clip_sha256 not in self.overlay_clips

    # ------------------------------------------------------------------ reading
    def departments(self) -> list[str]:
        return [d.code for d in self.registry.departments()]

    def pack(self, department: str) -> Any:
        if not self.registry.has(department):
            raise not_found("unknown_department", "Böyle bir bölüm yok.")
        return self.registry.pack(department)

    def languages(self) -> list[str]:
        return [lang for lang in LANGUAGES if self.registry.language_status(lang).complete]

    def check_language(self, language: str) -> str:
        if language not in self.languages():
            raise SafeError("language_unavailable", "Bu dil sunulmuyor.", status_code=422)
        return language

    def texts(self, department: str, language: str) -> dict[str, tuple[LocalClip, LocalClip]]:
        """Every editable wording of a department: key → (signed text, active text)."""
        pack = self.pack(department)
        signed = self.registry.signed_localized(department, language)
        active = self.registry.localized(department, language)
        # C-MED ruling (i): a relative's line whose translation waits for sign-off has no clip in that
        # language (the session shows the signed patient wording); it is not an editable text there.
        return {
            key: (signed.clips[key], active.clips[key])
            for key in editable_keys(pack)
            if key in signed.clips or not self.registry.translation_pending(department, language, key)
        }


# --- views ----------------------------------------------------------------------------------------------


def line_source(item: Any, parsed: OverlayKey) -> LineSource:
    origin = {"option": "option", "clarify": "clarify_template"}.get(parsed.field, "question")
    return LineSource(
        origin,
        kind=item.kind,
        section=item.section,
        module=item.module or "",
        red_flag=item.red_flag,
        ref=item.id,
    )


def _draft_view(draft: QuestionOverlayDraft, signed: LocalClip) -> dict[str, Any]:
    return {
        "id": str(draft.id),
        "text": draft.text,
        "text_sha256": draft.text_sha256,
        "author_role": draft.author_role,
        "updated_at": iso(draft.updated_at),
        # The pack was re-signed with other wording since the draft was written: it cannot be approved.
        "stale": draft.signed_text_sha256 != text_sha256(signed.text),
    }


def _signoff_view(row: QuestionOverlaySignoff) -> dict[str, Any]:
    return {
        "action": row.action,
        "approver_role": row.approver_role,
        "author_role": row.author_role,
        "decided_at": iso(row.decided_at),
        "signed_text_sha256": row.signed_text_sha256,
        "text_sha256": row.text_sha256,
        "clip_sha256": row.clip_sha256,
    }


def text_view(
    key: str,
    item: Any,
    signed: LocalClip,
    active: LocalClip,
    media: Media,
    draft: QuestionOverlayDraft | None,
    signoff: QuestionOverlaySignoff | None,
) -> dict[str, Any]:
    parsed = parse_key(key)
    assert parsed is not None  # noqa: S101 - the key comes from editable_keys
    source = line_source(item, parsed)
    return {
        "key": key,
        "field": parsed.field,
        "part": parsed.part,
        "signed_text": signed.text,
        "signed_sha256": text_sha256(signed.text),
        "text": active.text,
        "text_sha256": text_sha256(active.text),
        "state": "overlay" if active.text != signed.text else "signed",
        "draft": _draft_view(draft, signed) if draft is not None else None,
        "signoff": _signoff_view(signoff) if signoff is not None else None,
        "voice": media.voice_of(active, signed),
        "video": media.video_of(active, source),
    }


def _plain_predicate(pred: Predicate) -> dict[str, Any]:
    """A rule condition as the panel shows it (read-only): item ids, operators, codes and numbers."""
    for name, children in (("all", pred.all_), ("any", pred.any_)):
        if children is not None:
            return {name: [_plain_predicate(c) for c in children]}
    if pred.not_ is not None:
        return {"not": _plain_predicate(pred.not_)}
    (op,) = pred.operators()
    value = getattr(pred, op)
    value = getattr(value, "value", value)
    return {"item": pred.item, op.rstrip("_"): value}


def _predicate_items(pred: Predicate) -> set[str]:
    out = {pred.item} if pred.item else set()
    for child in [*(pred.all_ or ()), *(pred.any_ or ()), *([pred.not_] if pred.not_ else ())]:
        out |= _predicate_items(child)
    return out


def signed_followups(pack: Any, item_id: str, active_text: Mapping[str, LocalClip]) -> list[dict[str, Any]]:
    """The signed follow-ups of a question: every trigger an answer to it can fire, with the questions it
    opens. Structure is the pack's and read-only; the wording of each opened question is edited as its
    own catalogue entry."""
    out = []
    for trigger in pack.triggers:
        if item_id not in _predicate_items(trigger.when):
            continue
        opened = [
            i
            for i in pack.item_order
            if i != item_id
            and not pack.is_derived(i)
            and (i in trigger.activate_items or pack.items[i].module in trigger.activate_modules)
        ]
        out.append(
            {
                "trigger_id": trigger.id,
                "when": _plain_predicate(trigger.when),
                "modules": list(trigger.activate_modules),
                "items": [
                    {
                        "item_id": i,
                        "label": pack.items[i].label_tr,
                        "text": active_text[f"item:{i}:text"].text,
                        "red_flag": pack.items[i].red_flag,
                    }
                    for i in opened
                ],
            }
        )
    return out


def live_followups(values: Mapping[str, Any], department: str, item_id: str) -> dict[str, Any]:
    """Whether the model may phrase a follow-up after this question. ``recent`` lists the follow-ups
    actually asked, wording only; this build keeps no record of them, so the list is empty and
    ``records_available`` says so."""
    return {
        "enabled": bool(values["followup.enabled"]),
        "allowed": f"{department}/{item_id}" not in values[FOLLOWUP_BLOCK_KEY],
        "recent": [],
        "records_available": False,
    }


def _fold(text: str) -> str:
    """Case-insensitive search key; the dotted and dotless i of Turkish are one letter here."""
    return text.replace("İ", "i").replace("I", "i").replace("ı", "i").casefold()


def _keys_of(texts: Mapping[str, Any], item_id: str) -> list[str]:
    return [k for k in texts if (p := parse_key(k)) is not None and p.item_id == item_id]


async def _drafts(db: AsyncSession, department: str, language: str) -> dict[str, QuestionOverlayDraft]:
    draft = QuestionOverlayDraft
    rows = await db.execute(select(draft).where(draft.department == department, draft.language == language))
    return {d.item_key: d for d in rows.scalars()}


async def _signoffs(db: AsyncSession, department: str, language: str) -> dict[str, QuestionOverlaySignoff]:
    return {r.item_key: r for r in await latest_signoffs(db, department) if r.language == language}


async def department_view(
    db: AsyncSession,
    cat: Catalogue,
    values: Mapping[str, Any],
    department: str,
    language: str,
    *,
    search: str = "",
    only: str | None = None,
) -> dict[str, Any]:
    """The question table of one department in one language, searched and filtered."""
    pack = cat.pack(department)
    texts = cat.texts(department, cat.check_language(language))
    media = await load_media(db, cat.manifest)
    drafts = await _drafts(db, department, language)
    signoffs = await _signoffs(db, department, language)
    needle = _fold(search.strip())
    rows = []
    # Rows of each filter among the searched rows, before the filter: the panel shows them on its filter
    # segments and on the bulk actions, so a cost is visible before anyone asks for a quote.
    counts = {"all": 0, **{f: 0 for f in FILTERS}}
    for item_id in pack.item_order:
        item = pack.items[item_id]
        keys = _keys_of(texts, item_id)
        if not keys:
            continue  # a derived item is never asked
        views = [text_view(k, item, *texts[k], media, drafts.get(k), signoffs.get(k)) for k in keys]
        main = next(v for v in views if v["field"] == "text")
        row = {
            "item_id": item_id,
            "label": item.label_tr,
            "kind": item.kind,
            "tier": item.tier,
            "section": item.section,
            "module": item.module,
            "red_flag": item.red_flag,
            "text": main["text"],
            "texts": len(views),
            "overlays": sum(v["state"] == "overlay" for v in views),
            "drafts_pending": sum(v["draft"] is not None for v in views),
            "stale_media": sum(v["voice"]["state"] == "stale" for v in views),
            "voice": main["voice"]["state"],
            "video": main["video"]["state"],
            "followups": sum(item_id in _predicate_items(t.when) for t in pack.triggers),
            "live_followups": live_followups(values, department, item_id)["allowed"],
        }
        haystack = _fold(" ".join([item_id, item.label_tr, *(v["text"] for v in views)]))
        if needle and needle not in haystack:
            continue
        counts["all"] += 1
        counts["stale_media"] += bool(row["stale_media"])
        counts["drafts_pending"] += bool(row["drafts_pending"])
        counts["no_video"] += row["video"] != "lip_sync"
        counts["no_voice"] += row["voice"] == "missing"
        counts["red_flag"] += bool(row["red_flag"])
        if only == "no_voice" and row["voice"] != "missing":
            continue
        if only == "red_flag" and not row["red_flag"]:
            continue
        if only == "stale_media" and not row["stale_media"]:
            continue
        if only == "drafts_pending" and not row["drafts_pending"]:
            continue
        if only == "no_video" and row["video"] == "lip_sync":
            continue
        rows.append(row)
    return {
        "department": {"code": department, "name": pack.name_tr, "pack_hash": pack.hash},
        "language": language,
        "languages": cat.languages(),
        "counts": counts,
        "items": rows,
    }


async def departments_view(db: AsyncSession, cat: Catalogue) -> list[dict[str, Any]]:
    """Every department with what is waiting in it (drafts, active overlays), in every language."""
    drafts: dict[str, int] = {}
    for department in (await db.execute(select(QuestionOverlayDraft.department))).scalars():
        drafts[department] = drafts.get(department, 0) + 1
    overlays: dict[str, int] = {}
    for row in await latest_signoffs(db):
        if row.text is not None:
            overlays[row.department] = overlays.get(row.department, 0) + 1
    out = []
    for info in cat.registry.departments():
        pack = cat.registry.pack(info.code)
        out.append(
            {
                "code": info.code,
                "name": info.name_tr,
                "questions": sum(not pack.is_derived(i) for i in pack.item_order),
                "drafts_pending": drafts.get(info.code, 0),
                "overlays": overlays.get(info.code, 0),
            }
        )
    return out


async def item_view(
    db: AsyncSession, cat: Catalogue, values: Mapping[str, Any], department: str, item_id: str, language: str
) -> dict[str, Any]:
    """One question: its read-only structure, every wording with its draft, sign-off, clip and video,
    and its follow-ups."""
    pack = cat.pack(department)
    texts = cat.texts(department, cat.check_language(language))
    keys = _keys_of(texts, item_id)
    if not keys:
        raise not_found("unknown_item", "Bu bölümde böyle bir soru yok.")
    item = pack.items[item_id]
    media = await load_media(db, cat.manifest)
    drafts = await _drafts(db, department, language)
    signoffs = await _signoffs(db, department, language)
    active = {k: pair[1] for k, pair in texts.items()}
    return {
        "department": department,
        "language": language,
        "languages": cat.languages(),
        "item": {
            "item_id": item_id,
            "label": item.label_tr,
            "kind": item.kind,
            "tier": item.tier,
            "section": item.section,
            "module": item.module,
            "red_flag": item.red_flag,
            "options": [o.code for o in item.options],
            "min": item.min,
            "max": item.max,
        },
        "texts": [text_view(k, item, *texts[k], media, drafts.get(k), signoffs.get(k)) for k in keys],
        "followups": {
            "signed": signed_followups(pack, item_id, active),
            "live": live_followups(values, department, item_id),
        },
    }


# --- drafts, approval, rollback ---------------------------------------------------------------------------


async def _audit(db: AsyncSession, actor: Principal, action: str, target: str, **details: Any) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type="question_text",
        target_id=target,
        details={**details, "assertion": actor.assertion()},
    )


def check_wording(text: str, language: str) -> None:
    """The signed-template checks (``onvizit_protocols.wording_check``): the form rules, "siz" in every
    Turkish patient line and no diagnosis language. A pack text is never a line spoken to the child who
    answers (those are the signed RB-47 overlay), so the polite form is always the one checked here."""
    problems = wording_problems(text, language)
    if problems:
        raise SafeError(
            "invalid_text",
            "Metin kurallara uymuyor.",
            status_code=422,
            ids={"reason": problems[0], "reasons": ",".join(problems)},
        )


def is_red_flag(cat: Catalogue, department: str, key: str) -> bool:
    parsed = parse_key(key)
    item = cat.pack(department).items.get(parsed.item_id) if parsed is not None else None
    return bool(item is not None and item.red_flag)


def _signed_text(cat: Catalogue, department: str, language: str, key: str) -> tuple[LocalClip, LocalClip]:
    texts = cat.texts(department, cat.check_language(language))
    if key not in texts:
        raise not_found("unknown_text", "Bu bölümde böyle bir metin yok.")
    return texts[key]


async def save_draft(
    db: AsyncSession,
    cat: Catalogue,
    actor: Principal,
    *,
    department: str,
    language: str,
    key: str,
    text: str,
    base_sha256: str,
) -> QuestionOverlayDraft:
    """Create or replace the draft of one wording. ``base_sha256`` is the hash of the signed text the
    editor was shown: when the signed text is another one by now, the draft is refused."""
    role = acting_role(actor, EDIT_ROLES)
    signed, active = _signed_text(cat, department, language, key)
    check_wording(text, language)
    signed_sha = text_sha256(signed.text)
    if base_sha256 != signed_sha:
        raise conflict("signed_text_changed", "İmzalı metin değişmiş. Sayfayı yenileyin.")
    if text == active.text:
        raise SafeError("no_change", "Metin şu an kullanılan metinle aynı.", status_code=422)
    await lock_chain(db, LOCK)
    now = utcnow()
    table = QuestionOverlayDraft
    draft = (
        await db.execute(
            select(table).where(
                table.department == department, table.language == language, table.item_key == key
            )
        )
    ).scalar_one_or_none()
    if draft is None:
        draft = QuestionOverlayDraft(
            id=uuid7(), department=department, language=language, item_key=key, created_at=now
        )
        db.add(draft)
    draft.signed_text_sha256 = signed_sha
    draft.text, draft.text_sha256 = text, text_sha256(text)
    draft.author_sub, draft.author_role, draft.updated_at = actor.sub, role, now
    await db.flush()
    await _audit(
        db,
        actor,
        "catalogue.draft_saved",
        text_ref(department, language, key),
        key=key,
        role=role,
        signed_text_sha256=signed_sha,
        text_sha256=draft.text_sha256,
    )
    return draft


async def _draft(db: AsyncSession, draft_id: Any) -> QuestionOverlayDraft:
    draft = await db.get(QuestionOverlayDraft, draft_id)
    if draft is None:
        raise not_found("unknown_draft", "Taslak bulunamadı.")
    return draft


async def discard_draft(db: AsyncSession, actor: Principal, draft_id: Any) -> None:
    role = acting_role(actor, (*EDIT_ROLES, *APPROVE_ROLES))
    await lock_chain(db, LOCK)
    draft = await _draft(db, draft_id)
    await db.execute(delete(QuestionOverlayDraft).where(QuestionOverlayDraft.id == draft.id))
    await _audit(
        db,
        actor,
        "catalogue.draft_discarded",
        text_ref(draft.department, draft.language, draft.item_key),
        key=draft.item_key,
        role=role,
        text_sha256=draft.text_sha256,
    )


async def approve(
    db: AsyncSession,
    cat: Catalogue,
    actor: Principal,
    draft_id: Any,
    *,
    text_sha256_seen: str,
    two_person: bool,
    red_flag_acknowledged: bool = False,
) -> QuestionOverlaySignoff:
    """Make a draft the active wording. The approver names the hash of the text they read; the row
    records that exact text, its hashes and both roles, and can never be changed. The signed-template
    checks run again; the wording of a red-flag question is signed only with the warning acknowledged."""
    role = acting_role(actor, APPROVE_ROLES)
    await lock_chain(db, LOCK)
    draft = await _draft(db, draft_id)
    if text_sha256_seen != draft.text_sha256:
        raise conflict("draft_changed", "Taslak siz okurken değişti. Yeniden okuyup onaylayın.")
    check_wording(draft.text, draft.language)
    if is_red_flag(cat, draft.department, draft.item_key) and not red_flag_acknowledged:
        raise SafeError(
            "red_flag_ack_required",
            "Bu bir kırmızı bayrak sorusu. Uyarıyı okuyup onaylayarak imzalayın.",
            status_code=409,
        )
    signed, _ = _signed_text(cat, draft.department, draft.language, draft.item_key)
    if draft.signed_text_sha256 != text_sha256(signed.text):
        raise conflict("signed_text_changed", "İmzalı metin değişmiş; taslak artık geçerli değil.")
    if two_person and actor.sub == draft.author_sub:
        raise SafeError("second_person_required", "Taslağı yazan kişi onaylayamaz.", status_code=403)
    row = QuestionOverlaySignoff(
        department=draft.department,
        language=draft.language,
        item_key=draft.item_key,
        action="approve",
        signed_text_sha256=draft.signed_text_sha256,
        text=draft.text,
        text_sha256=draft.text_sha256,
        clip_sha256=localized_clip(draft.text, draft.language).sha256,
        author_sub=draft.author_sub,
        author_role=draft.author_role,
        approver_sub=actor.sub,
        approver_role=role,
        decided_at=utcnow(),
    )
    db.add(row)
    await db.execute(delete(QuestionOverlayDraft).where(QuestionOverlayDraft.id == draft.id))
    await db.flush()
    await _audit(
        db,
        actor,
        "catalogue.approved",
        text_ref(row.department, row.language, row.item_key),
        key=row.item_key,
        signoff_id=row.id,
        approver_role=role,
        author_role=row.author_role,
        signed_text_sha256=row.signed_text_sha256,
        text_sha256=row.text_sha256,
        clip_sha256=row.clip_sha256,
        red_flag=is_red_flag(cat, row.department, row.item_key),
    )
    await cat.refresh(db)
    return row


def wording_stack(rows: Iterable[QuestionOverlaySignoff]) -> list[QuestionOverlaySignoff]:
    """The signed wordings of a text in force, oldest first: an approval adds one, a rollback takes the
    last one away. The top one is the wording in use; none: the signed pack text."""
    stack: list[QuestionOverlaySignoff] = []
    for row in rows:
        if row.action == "approve":
            stack.append(row)
        elif stack:
            stack.pop()
    return stack


async def rollback(
    db: AsyncSession, cat: Catalogue, actor: Principal, *, department: str, language: str, key: str
) -> QuestionOverlaySignoff:
    """Back to the previous signed wording in one action (the one in use before the last approval still in
    force; none: the signed pack text). Refused when the text already runs on the signed pack text."""
    role = acting_role(actor, APPROVE_ROLES)
    signed, _ = _signed_text(cat, department, language, key)
    await lock_chain(db, LOCK)
    table = QuestionOverlaySignoff
    rows = list(
        (
            await db.execute(
                select(table)
                .where(table.department == department, table.language == language, table.item_key == key)
                .order_by(table.id)
            )
        ).scalars()
    )
    stack = wording_stack(rows)
    if not stack:
        raise conflict("no_overlay", "Bu metin zaten imzalı haliyle kullanılıyor.")
    replaced = stack.pop()
    back = stack[-1] if stack else None
    row = QuestionOverlaySignoff(
        department=department,
        language=language,
        item_key=key,
        action="rollback",
        signed_text_sha256=text_sha256(signed.text),
        text=back.text if back is not None else None,
        text_sha256=back.text_sha256 if back is not None else None,
        clip_sha256=back.clip_sha256 if back is not None else None,
        approver_sub=actor.sub,
        approver_role=role,
        decided_at=utcnow(),
    )
    db.add(row)
    await db.flush()
    await _audit(
        db,
        actor,
        "catalogue.rolled_back",
        text_ref(department, language, key),
        key=key,
        signoff_id=row.id,
        approver_role=role,
        signed_text_sha256=row.signed_text_sha256,
        replaced_text_sha256=replaced.text_sha256,
        restored_text_sha256=row.text_sha256,
    )
    await cat.refresh(db)
    return row


def blocked_items(values: Mapping[str, Any], department: str, item_id: str, allowed: bool) -> list[str]:
    """``followup.blocked_items`` with this question switched."""
    entry = f"{department}/{item_id}"
    current = [e for e in values[FOLLOWUP_BLOCK_KEY] if e != entry]
    return sorted(current if allowed else [*current, entry])
