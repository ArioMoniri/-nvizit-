"""Regenerating the voice clip and the video of a catalogue wording (owner decision 72, RB-45).

Providers sit behind one backend with closed results. Per kind the provider is a setting: ``auto`` (the
cloud provider when a key is connected, else the on-prem endpoint), ``cloud``, ``on_prem`` or ``off``.
Video has one more rung: with no video provider the line is voice only (owner decision 53), which is the
baseline and never an error for the patient.

Nothing is sent to a provider without a quote and the admin's confirm token. A paid provider is also
held to a spend cap a day. A regeneration is a background job; each item is rendered from the wording
that is active when the job reaches it, and only when that wording still has the hash that was quoted.
A clip is keyed by the hash of its text, so media rendered for other wording is never played.

Quality (owner decision 110): each render is asked for the quality set in the panel (``media.voice.quality``,
``media.video.quality``); the speech service keeps the master at that quality next to the booth's playback
copy and answers with the quality reached, the master's record and the audio hash. A *higher-quality
regeneration* (``upgrade``) re-renders, for one line, a department or every department, the media that is
below the chosen quality: the same text and the same speaker (a voice is re-rendered only by the provider
whose character it is: Viva's cloud voice, Vela's on-prem one). A regenerated voice no longer matches the
lip-sync video made from it: the video is then ``redo`` ("video yeniden gerekli") until made again.

Pacing (on-site report: a forms activation of 89 departments started 178 jobs at once, and the local speech
server answered 74 % of the lines with 500): every render of every job passes one gate per kind and
provider, at most ``media.render.max_parallel`` at once (2) and each start ``media.render.pace_ms`` after the
one before (250 ms). A line the provider answered with a server error (``server_error``, a 5xx) is tried
again after a growing wait (2 s, then 6 s), outside the gate. A line that still fails stays in its job with
its reason and is listed by :func:`failed_lines` until it is rendered, so the panel can render it again.

Quotes, jobs, assets and audit rows carry ids, hashes and counts: never wording, never a key.
"""

from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import logging
import re
import secrets
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from onvizit_obs import SafeError
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text
from onvizit_protocols.expression import expression_for
from onvizit_protocols.overlay import parse_key
from onvizit_protocols.voices import SPEAKERS, provider_of
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit, settings_store
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.catalogue import (
    VIDEO,
    VOICE,
    Catalogue,
    acting_role,
    conflict,
    line_source,
    load_media,
    not_found,
)
from onvizit_api.chain import lock_chain
from onvizit_api.ids import uuid7
from onvizit_api.models import MediaAsset, MediaJob, MediaQuote

logger = logging.getLogger("onvizit.media")

KINDS = (VOICE, VIDEO)
CLOUD, ON_PREM = "cloud", "on_prem"
CHOICES = ("auto", CLOUD, ON_PREM, "off")
MEDIA_ROLES = ("platform_operator", "content_author")
#: Why an item or a whole job did not render. Closed: a provider's own message never leaves the adapter.
FAILURES = frozenset(
    {
        "provider_unavailable",
        "text_changed",
        "unreachable",
        "timeout",
        "quota",
        "rejected",
        "bad_response",
        "server_error",
        "language_unavailable",
        "no_voice_clip",
        "no_plate",
        "qc_failed",
        "interrupted",
        "internal",
    }
)
QUOTE_TTL = timedelta(minutes=10)
#: Credits one lip-synced line costs at the cloud video provider (measured on the approved lines).
CREDITS_PER_VIDEO_LINE = 18.48
MAX_ITEMS = 500
LOCK = "media_jobs"
TZ = ZoneInfo("Europe/Istanbul")
CAP_KEYS = {VOICE: "media.daily_cap.voice_chars", VIDEO: "media.daily_cap.video_items"}
PROVIDER_KEYS = {VOICE: "media.voice.provider", VIDEO: "media.video.provider"}
QUALITY_KEYS = {VOICE: "media.voice.quality", VIDEO: "media.video.quality"}
#: Qualities of each kind, lowest first (owner decision 110).
QUALITIES = {VOICE: ("standard", "high", "studio"), VIDEO: ("720", "1080", "original")}


def below(kind: str, have: str | None, wanted: str) -> bool:
    """Media made at ``have`` (None: before qualities were recorded, i.e. the lowest) is below ``wanted``."""
    ranks = QUALITIES[kind]
    return ranks.index(have if have in ranks else ranks[0]) < ranks.index(wanted)


@dataclass(frozen=True)
class ProviderStatus:
    """What is connected, by presence only. ``reachable`` is false when the speech service did not
    answer; nothing is then connected as far as a regeneration is concerned."""

    voice_cloud: bool = False
    voice_on_prem: bool = False
    video_cloud: bool = False
    video_on_prem: bool = False
    reachable: bool = True

    def has(self, kind: str, provider: str) -> bool:
        return bool(getattr(self, f"{kind}_{provider}"))


@dataclass(frozen=True)
class Selection:
    """``mode`` is ``cloud`` or ``on_prem`` (a provider renders), ``voice_only`` (video only: no video
    provider, the line is spoken with the generic plate), ``off`` or ``unavailable``."""

    mode: str

    @property
    def provider(self) -> str | None:
        return self.mode if self.mode in (CLOUD, ON_PREM) else None

    @property
    def paid(self) -> bool:
        return self.mode == CLOUD


def select_provider(kind: str, choice: str, status: ProviderStatus) -> Selection:
    """The provider a regeneration of ``kind`` uses under ``choice``."""
    if kind not in KINDS or choice not in CHOICES:
        raise ValueError("unknown kind or choice")
    if choice == "off":
        return Selection("off")
    wanted = (CLOUD, ON_PREM) if choice == "auto" else (choice,)
    for provider in wanted:
        if status.has(kind, provider):
            return Selection(provider)
    return Selection("voice_only" if kind == VIDEO else "unavailable")


@dataclass(frozen=True)
class Rendered:
    """The result of one render: done with what was stored, or failed with one of :data:`FAILURES`."""

    ok: bool
    reason: str | None = None
    fingerprint: str = ""
    bytes: int = 0
    duration_ms: int | None = None
    #: Owner decision 110: the quality reached, the master's record and the audio hash (voice: of the
    #: playback copy; video: of the clip it was lip-synced to). Absent from an older speech service.
    quality: str | None = None
    master: dict[str, Any] | None = None
    audio_sha256: str | None = None
    #: How many times the line was sent (a server error is tried again, :data:`RETRYABLE`).
    attempts: int = 1

    @classmethod
    def failed(cls, reason: str) -> Rendered:
        return cls(False, reason if reason in FAILURES else "bad_response")


class MediaBackend(Protocol):
    async def providers(self) -> ProviderStatus: ...

    async def render(
        self,
        kind: str,
        provider: str,
        *,
        text: str,
        language: str,
        expression: str,
        quality: str | None = None,
    ) -> Rendered: ...

    async def fetch(self, kind: str, clip_sha256: str) -> tuple[bytes, str] | None: ...

    async def store(self, kind: str, clip_sha256: str, **fields: Any) -> Rendered: ...


def parse_rendered(body: Any) -> Rendered:
    """The speech service's answer to a render as a closed result. Anything unexpected is a failure."""
    if not isinstance(body, dict):
        return Rendered.failed("bad_response")
    if body.get("status") != "done":
        return Rendered.failed(str(body.get("reason")))
    size, fingerprint, duration = body.get("bytes"), body.get("fingerprint"), body.get("duration_ms")
    if type(size) is not int or size <= 0 or not isinstance(fingerprint, str) or not fingerprint:
        return Rendered.failed("bad_response")
    if duration is not None and (type(duration) is not int or duration <= 0):
        duration = None
    reached = body.get("quality")
    reached = reached if any(reached in q for q in QUALITIES.values()) else None
    audio = body.get("audio_sha256")
    audio = audio if isinstance(audio, str) and _SHA.match(audio) else None
    return Rendered(True, None, fingerprint[:64], size, duration, reached, _master(body.get("master")), audio)


_SHA = re.compile(r"^[0-9a-f]{64}$")
_MASTER_KEYS = ("format", "sample_rate", "bitrate", "bytes")


def _master(found: Any) -> dict[str, Any] | None:
    """A master record as the speech service gave it, kept to known fields: ``object_key`` and
    ``sha256`` (what the media pack reads), format, sample rate or bitrate, size."""
    if not isinstance(found, dict) or not _SHA.match(str(found.get("sha256", ""))):
        return None
    key = found.get("object_key")
    if not isinstance(key, str) or not 0 < len(key) <= 256 or ".." in key:
        return None
    extra = {k: found.get(k) for k in _MASTER_KEYS if isinstance(found.get(k), (int, str, type(None)))}
    return {"object_key": key, "sha256": found["sha256"], **extra}


def parse_status(body: Any) -> ProviderStatus:
    if not isinstance(body, dict):
        return ProviderStatus(reachable=False)

    def has(kind: str, provider: str) -> bool:
        group = body.get(kind)
        return isinstance(group, dict) and group.get(provider) is True

    return ProviderStatus(has(VOICE, CLOUD), has(VOICE, ON_PREM), has(VIDEO, CLOUD), has(VIDEO, ON_PREM))


class InferenceMedia:
    """The media routes of the speech service (``/internal/media``)."""

    def __init__(self, inference: Any) -> None:
        self.inference = inference

    async def providers(self) -> ProviderStatus:
        return parse_status(await self.inference.media_providers())

    async def render(
        self,
        kind: str,
        provider: str,
        *,
        text: str,
        language: str,
        expression: str,
        quality: str | None = None,
    ) -> Rendered:
        body = await self.inference.media_render(kind, provider, text, language, expression, quality)
        return Rendered.failed("unreachable") if body is None else parse_rendered(body)

    async def fetch(self, kind: str, clip_sha256: str) -> tuple[bytes, str] | None:
        return await self.inference.media_file(kind, clip_sha256)

    async def store(self, kind: str, clip_sha256: str, **fields: Any) -> Rendered:
        """A clip or video from an offline clip kit, stored where a render here would put it."""
        body = await self.inference.media_import({"kind": kind, "clip_sha256": clip_sha256, **fields})
        return Rendered.failed("unreachable") if body is None else parse_rendered(body)

    async def balances(self) -> dict[str, Any]:
        """What the providers say is left (owner decision 106): the voice provider's characters this
        period; the lip-sync provider exposes no balance to the speech service, so that one is None."""
        sub = await self.inference.voice_subscription()
        count, limit = (sub or {}).get("character_count"), (sub or {}).get("character_limit")
        left = max(0, limit - count) if isinstance(count, int) and isinstance(limit, int) else None
        return {"voice_characters": left, "video_credits": None}


# --- cap ------------------------------------------------------------------------------------------------


def day_start(now: datetime) -> datetime:
    return now.astimezone(TZ).replace(hour=0, minute=0, second=0, microsecond=0)


async def spent_today(db: AsyncSession, kind: str, now: datetime) -> int:
    """What paid jobs of ``kind`` took from today's cap: characters for voice, items for video. A job
    that failed as a whole took nothing."""
    amount = MediaJob.characters if kind == VOICE else MediaJob.item_count
    query = select(func.coalesce(func.sum(amount), 0)).where(
        MediaJob.kind == kind,
        MediaJob.paid.is_(True),
        MediaJob.status != "failed",
        MediaJob.created_at >= day_start(now),
    )
    return int((await db.execute(query)).scalar_one())


def cost(kind: str, characters: int, items: int) -> int:
    return characters if kind == VOICE else items


async def cap_view(db: AsyncSession, values: Mapping[str, Any], kind: str, now: datetime) -> dict[str, int]:
    limit, used = int(values[CAP_KEYS[kind]]), await spent_today(db, kind, now)
    return {"limit": limit, "used": used, "remaining": max(0, limit - used)}


# --- quote ----------------------------------------------------------------------------------------------


def token_sha256(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def cloud_generation_off(values: Mapping[str, Any], status: ProviderStatus) -> bool:
    """Both paid cloud providers are off: for voice and for video, either the panel's choice leaves the
    cloud out (``on_prem`` or ``off``) or no cloud provider is connected (the pod: the speech service
    never calls one there, ``connections.PAID_CLOUD``). The panel then shows the on-prem line instead of
    the credit banner and its generate buttons, and "every department at a higher quality" and any paid
    render are refused here (403 ``cloud_generation_off``). Unknown (the speech service did not answer):
    not off, the banner stays as it was."""
    if not status.reachable:
        return False
    return not any(
        values.get(PROVIDER_KEYS[kind], "auto") in ("auto", CLOUD) and status.has(kind, CLOUD)
        for kind in KINDS
    )


def cloud_off_refusal() -> SafeError:
    return SafeError(
        "cloud_generation_off",
        "Bulut üretimi bu kurulumda kapalıdır. Eksik ses/video satırları kurum içi seslendirmeyle "
        "karşılanıyor; tam kit birleşik paketi getirir.",
        status_code=403,
    )


def unavailable(mode: str) -> SafeError:
    return SafeError(
        "provider_unavailable",
        "Bu iş için bağlı bir sağlayıcı yok.",
        status_code=409,
        ids={"mode": mode},
    )


async def plan_items(
    db: AsyncSession,
    cat: Catalogue,
    kind: str,
    department: str,
    language: str,
    keys: Sequence[str] | None,
    stale_only: bool,
    media: Any = None,
    upgrade_to: str | None = None,
) -> list[dict[str, Any]]:
    """What a regeneration would render: one entry per distinct active wording, ids and hashes only.

    ``keys`` names wordings; without it every wording of the department is taken. ``stale_only`` keeps
    the wordings whose media no longer matches (voice: no clip for the active text; video: no lip-synced
    video, or one made from a clip since regenerated). ``upgrade_to`` keeps the wordings that have media
    made below that quality (owner decision 110), each with the speaker of its clip. An option label
    never gets a video."""
    texts = cat.texts(department, cat.check_language(language))
    pack = cat.pack(department)
    if keys is not None:
        unknown = [k for k in keys if k not in texts]
        if unknown:
            raise not_found("unknown_text", "Bu bölümde böyle bir metin yok.")
    media = media or await load_media(db, cat.manifest)
    items: dict[str, dict[str, Any]] = {}
    for key in keys if keys is not None else texts:
        signed, active = texts[key]
        parsed = parse_key(key)
        assert parsed is not None  # noqa: S101 - the key is an editable key
        speaker = None
        if kind == VIDEO:
            state = media.video_of(active, line_source(pack.items[parsed.item_id], parsed))
            if not state.get("eligible", True) or (stale_only and state["state"] == "lip_sync"):
                continue
        else:
            state = media.voice_of(active, signed)
            if stale_only and state["state"] == "ready":
                continue
            speaker = state.get("speaker")
        if upgrade_to is not None and (
            state["state"] not in ("ready", "lip_sync") or not below(kind, state.get("quality"), upgrade_to)
        ):
            continue
        items.setdefault(
            active.sha256,
            {
                "department": department,
                "language": language,
                "key": key,
                "clip_sha256": active.sha256,
                "characters": len(active.spoken),
                **({"speaker": speaker} if upgrade_to is not None and speaker else {}),
            },
        )
    return list(items.values())


def booth_lines(cat: Catalogue, values: Mapping[str, Any]) -> list[str]:
    """The booth's own Turkish lines meant for Viva: the signed phrases spoken as clips (not templates, not
    Vela's) and her intro, hand-over and return lines from the settings (owner decision 106)."""
    from onvizit_protocols.dialogue import VELA_PHRASES
    from onvizit_protocols.phrases import PhraseFileError, cached_phrases

    from onvizit_api.settings_registry import presentation

    texts: list[str] = []
    directory = getattr(cat.registry, "phrases_dir", None)
    if directory is not None:
        try:
            # Vela's phrases (owner decisions 103-105) are never Viva's clips: not counted as missing.
            phrases = cached_phrases(Path(directory), "tr").phrases
            texts += [p.text for p in phrases if not p.template and p.id not in VELA_PHRASES]
        except PhraseFileError:
            logger.info("booth_phrases_unreadable")  # the phrase gate reports this file; count the rest
    if values:
        shown = presentation(values)
        texts += [
            *shown["host"]["intro_lines"],
            shown["colleague"]["handover_line"],
            shown["colleague"]["return_line"],
        ]
    return [t for t in dict.fromkeys(t.strip() for t in texts) if t]


async def missing_videos(
    db: AsyncSession,
    cat: Catalogue,
    backend: Any = None,
    values: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Lines meant for Viva that are not complete yet (owner decisions 93, 106: the panel shows a banner
    until there are none): question lines with no lip-synced video, question wordings and the booth's own
    signed lines with no clip of her cloud voice. With what completing them would cost (characters for the
    voice provider, credits for lip-sync), the providers' balance where they expose one, and whether it
    covers that. Until completed a line is said by Vela, or by Viva without lip-sync (owner decision 103).
    With both paid providers off (:func:`cloud_generation_off`) no balance is asked and the answer says
    ``cloud_generation: "off"``, so the panel shows the on-prem line instead of credits and buttons."""
    media = await load_media(db, cat.manifest)
    rows, lines, characters = [], set(), 0
    redo_total = 0
    for dep in cat.departments():
        videos = await plan_items(db, cat, VIDEO, dep, "tr", None, True, media)
        voices = await plan_items(db, cat, VOICE, dep, "tr", None, True, media)
        lines |= {(dep, i["key"]) for i in [*videos, *voices]}
        characters += sum(i["characters"] for i in voices)
        redo = sum(1 for i in videos if media.has_video(i["clip_sha256"]))
        redo_total += redo
        rows.append(
            {"department": dep, "missing": len(videos), "voice_missing": len(voices), "video_redo": redo}
        )
    booth = []
    for text in booth_lines(cat, values or {}):
        try:
            spoken = normalise_clip_text(text, "tr")
        except (ValueError, KeyError):
            continue
        if not media.has_voice(clip_sha256(spoken, "tr")):
            booth.append(spoken)
    total = sum(r["missing"] for r in rows)
    voice_lines = sum(r["voice_missing"] for r in rows) + len(booth)
    voice_chars = characters + sum(len(t) for t in booth)
    credits = round(total * CREDITS_PER_VIDEO_LINE, 2)
    balance = {"voice_characters": None, "video_credits": None}
    # Whether a paid cloud provider is connected at all (presence only, no provider is called): on a pod
    # with none the banner says how its videos are made (the offline clip kit) instead of what they cost,
    # and no balance is asked for. Paid generation switched off on the pod (#419): no balance either.
    status = await backend.providers() if hasattr(backend, "providers") else ProviderStatus(reachable=False)
    cloud_off = backend is not None and cloud_generation_off(values or {}, status)
    reader = None if cloud_off else getattr(backend, "balances", None)
    if reader is not None and (status.voice_cloud or status.video_cloud):
        try:
            balance |= {k: v for k, v in (await reader() or {}).items() if k in balance}
        except Exception:  # noqa: BLE001 - a balance is a hint; the banner stands without it
            logger.info("media_balance_unavailable")
    voice_left, credits_left = balance["voice_characters"], balance["video_credits"]
    return {
        "paid_connected": {"voice": status.voice_cloud, "video": status.video_cloud},
        "total": total,
        "credits_per_line": CREDITS_PER_VIDEO_LINE,
        "credits": credits,
        "lines": len(lines) + len(booth),
        # Owner decision 110: of ``total``, lines whose lip-sync video was made from a clip since
        # regenerated ("video yeniden gerekli"); the booth shows the listening pose for them.
        "video_redo": redo_total,
        "voice": {"lines": voice_lines, "characters": voice_chars, "booth_lines": len(booth)},
        "balance": balance,
        "affordable": {
            "voice": None if voice_left is None else voice_left >= voice_chars,
            "video": None if credits_left is None else credits_left >= credits,
        },
        "departments": [r for r in rows if r["missing"] or r["voice_missing"]],
        "cloud_generation": "off" if cloud_off else "on",
    }


def vela_lines(
    cat: Catalogue, media: Any, kind: str, provider: str, items: Sequence[Mapping[str, Any]]
) -> dict:
    """Owner decisions 103, 104: the quoted lines that are Vela's if the cloud voice stays off: a voice
    rendered on the pod is hers, and a line with no clip of the host's cloud voice is said live by her
    (a lip-sync video is made only from the host's clip). Keys only, the first 50."""
    keys = []
    for item in items:
        signed, active = cat.texts(item["department"], item["language"])[item["key"]]
        if (kind == VOICE and provider == ON_PREM) or not media.is_vivas(active, signed):
            keys.append(item["key"])
    return {"count": len(keys), "keys": keys[:50]}


async def quote(
    db: AsyncSession,
    cat: Catalogue,
    backend: MediaBackend,
    values: Mapping[str, Any],
    actor: Principal,
    *,
    kind: str,
    department: str | None,
    language: str,
    keys: Sequence[str] | None,
    stale_only: bool,
    upgrade: bool = False,
    paid_allowed: bool = True,
) -> dict[str, Any]:
    """What a regeneration would send and to whom, with a confirm token when it may run. No provider is
    called. Over the cap the answer says so and carries no token.

    ``upgrade`` (owner decision 110): re-render, at the quality set in the panel, the media of the scope
    (``keys`` of one department, a whole department, or every department when ``department`` is None)
    that was made below it. A voice keeps its speaker: a line is re-rendered only by its character's own
    provider (``other_speaker`` counts the lines left out). Every department at once takes the first
    500 lines; ``more`` says how many are left for the next run.

    ``paid_allowed`` false (the on-prem profile, on-site P0): a quote that would go to a paid cloud provider
    is refused before anything is planned or kept; the pod renders on its own servers or not at all."""
    acting_role(actor, MEDIA_ROLES)
    status = await backend.providers()
    if upgrade and department is None and cloud_generation_off(values, status):
        raise cloud_off_refusal()  # the banner's "Tümünü: daha yüksek kalitede yeniden üret"
    if keys is None and not stale_only and not upgrade:
        raise SafeError("scope_required", "Neyin yenileneceği belirtilmeli.", status_code=422)
    if department is None and (keys is not None or not upgrade):
        raise SafeError("scope_required", "Neyin yenileneceği belirtilmeli.", status_code=422)
    wanted = values[QUALITY_KEYS[kind]]
    media = await load_media(db, cat.manifest)
    items: list[dict[str, Any]] = []
    for dep in cat.departments() if department is None else [department]:
        items += await plan_items(
            db, cat, kind, dep, language, keys, stale_only, media, wanted if upgrade else None
        )
    selection = select_provider(kind, values[PROVIDER_KEYS[kind]], status)
    if selection.paid and not paid_allowed:
        raise cloud_media_off()
    other = 0
    if upgrade and kind == VOICE and selection.provider is not None:
        mine = [
            i
            for i in items
            if i.get("speaker") in SPEAKERS and provider_of(i["speaker"]) == selection.provider
        ]
        other, items = len(items) - len(mine), mine
    if not items:
        raise SafeError("nothing_to_render", "Yenilenecek bir şey yok.", status_code=422)
    more = 0
    if len(items) > MAX_ITEMS:
        if department is not None:
            raise SafeError("too_many_items", "Tek seferde en çok 500 öğe yenilenir.", status_code=422)
        more, items = len(items) - MAX_ITEMS, items[:MAX_ITEMS]
    if selection.provider is None:
        raise unavailable(selection.mode)
    now = utcnow()
    characters = sum(i["characters"] for i in items) if kind == VOICE else 0
    cap = await cap_view(db, values, kind, now) if selection.paid else None
    within = cap is None or cost(kind, characters, len(items)) <= cap["remaining"]
    out = {
        "kind": kind,
        "provider": selection.provider,
        "paid": selection.paid,
        "item_count": len(items),
        "characters": characters,
        "credits": round(len(items) * CREDITS_PER_VIDEO_LINE, 2)
        if kind == VIDEO and selection.paid
        else None,
        "cap": cap,
        "within_cap": within,
        "vela_lines": vela_lines(cat, media, kind, selection.provider, items),
        "quality": wanted,
        "upgrade": upgrade,
        "other_speaker": other,
        "more": more,
        "confirm_token": None,
        "expires_at": None,
    }
    if not within:
        return out
    token = secrets.token_urlsafe(32)
    db.add(
        MediaQuote(
            id=uuid7(),
            token_sha256=token_sha256(token),
            kind=kind,
            provider=selection.provider,
            paid=selection.paid,
            items=items,
            item_count=len(items),
            characters=characters,
            requested_by=actor.sub,
            created_at=now,
            expires_at=now + QUOTE_TTL,
            quality=wanted,
            upgrade=upgrade,
        )
    )
    await db.flush()
    return {**out, "confirm_token": token, "expires_at": iso(now + QUOTE_TTL)}


def cloud_media_off() -> SafeError:
    """The on-prem profile buys nothing: cloud voice and video generation is off there (on-site P0)."""
    return SafeError("cloud_media_off", "Bulut üretimi bu kurulumda kapalıdır.", status_code=403)


async def confirm(
    db: AsyncSession,
    backend: MediaBackend,
    values: Mapping[str, Any],
    actor: Principal,
    token: str,
    paid_allowed: bool = True,
) -> MediaJob:
    """Turn a quote into a queued job. The token is the admin's explicit yes to exactly what was quoted:
    it works once, for the admin who asked, within ten minutes, while the same provider is still the one
    selected and the day's cap still has room."""
    role = acting_role(actor, MEDIA_ROLES)
    await lock_chain(db, LOCK)
    found = await db.execute(select(MediaQuote).where(MediaQuote.token_sha256 == token_sha256(token)))
    q = found.scalar_one_or_none()
    if q is None or q.requested_by != actor.sub:
        raise not_found("quote_not_found", "Bu onay kodu geçerli değil.")
    now = utcnow()
    if q.used_at is not None:
        raise conflict("quote_used", "Bu onay kodu zaten kullanıldı.")
    if q.expires_at <= now:
        raise SafeError("quote_expired", "Onay süresi doldu. Yeniden fiyat alın.", status_code=410)
    # A paid quote whose provider is off now is refused here as outdated (``quote_outdated``).
    selection = select_provider(q.kind, values[PROVIDER_KEYS[q.kind]], await backend.providers())
    if selection.provider != q.provider:
        raise conflict("quote_outdated", "Sağlayıcı değişti. Yeniden fiyat alın.")
    if (q.paid or selection.paid) and not paid_allowed:
        raise cloud_media_off()
    if q.quality is not None and values[QUALITY_KEYS[q.kind]] != q.quality:
        raise conflict("quote_outdated", "Kalite ayarı değişti. Yeniden fiyat alın.")
    if q.paid:
        cap = await cap_view(db, values, q.kind, now)
        if cost(q.kind, q.characters, q.item_count) > cap["remaining"]:
            raise conflict("daily_cap_reached", "Günlük harcama sınırına ulaşıldı.")
    q.used_at = now
    job = MediaJob(
        id=uuid7(),
        kind=q.kind,
        provider=q.provider,
        paid=q.paid,
        status="queued",
        items=[{**item, "status": "queued", "reason": None} for item in q.items],
        item_count=q.item_count,
        done_count=0,
        failed_count=0,
        characters=q.characters,
        requested_by=actor.sub,
        requested_role=role,
        created_at=now,
        quality=q.quality,
        upgrade=q.upgrade,
    )
    db.add(job)
    await db.flush()
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action="catalogue.media_regenerate",
        target_type="media_job",
        target_id=str(job.id),
        details={
            "kind": job.kind,
            "provider": job.provider,
            "paid": job.paid,
            "role": role,
            "item_count": job.item_count,
            "characters": job.characters,
            "quality": job.quality,
            "upgrade": job.upgrade,
            "items": [
                {k: item[k] for k in ("department", "language", "key", "clip_sha256")} for item in q.items
            ],
            "assertion": actor.assertion(),
        },
    )
    return job


def job_view(job: MediaJob) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "kind": job.kind,
        "provider": job.provider,
        "paid": job.paid,
        "status": job.status,
        "failure_reason": job.failure_reason,
        "item_count": job.item_count,
        "done_count": job.done_count,
        "failed_count": job.failed_count,
        "characters": job.characters,
        "quality": job.quality,
        "upgrade": job.upgrade,
        "requested_role": job.requested_role,
        "created_at": iso(job.created_at),
        "started_at": iso(job.started_at) if job.started_at else None,
        "finished_at": iso(job.finished_at) if job.finished_at else None,
        "items": [
            {
                k: item.get(k)
                for k in ("department", "language", "key", "clip_sha256", "status", "reason", "attempts")
                if k != "attempts" or item.get(k)
            }
            for item in job.items
        ],
    }


async def recent_jobs(db: AsyncSession, limit: int = 50) -> list[dict[str, Any]]:
    rows = await db.execute(select(MediaJob).order_by(MediaJob.created_at.desc()).limit(limit))
    return [job_view(job) for job in rows.scalars()]


FAILED_WINDOW = timedelta(days=30)


async def failed_lines(db: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """Lines whose latest render in the last 30 days failed and that have no media rendered since, per
    kind, department and language: the keys to render again (``POST /media/quote`` with ``keys``) and how
    many failed for which reason. Ids and hashes only."""
    since = (now or utcnow()) - FAILED_WINDOW
    jobs = (
        await db.execute(select(MediaJob).where(MediaJob.created_at >= since).order_by(MediaJob.created_at))
    ).scalars()
    latest: dict[tuple[str, str], tuple[MediaJob, Mapping[str, Any]]] = {}
    for job in jobs:
        for item in job.items:
            if item.get("status") in ("done", "failed"):
                latest[(job.kind, str(item.get("clip_sha256")))] = (job, item)
    failed = {k: v for k, v in latest.items() if v[1].get("status") == "failed"}
    if failed:
        assets = await db.execute(
            select(MediaAsset.kind, MediaAsset.clip_sha256, MediaAsset.rendered_at).where(
                MediaAsset.clip_sha256.in_({sha for _, sha in failed})
            )
        )
        for kind, sha, rendered_at in assets.all():
            entry = failed.get((kind, sha))
            if entry is not None and rendered_at is not None and rendered_at >= entry[0].created_at:
                del failed[(kind, sha)]
    groups: dict[tuple[str, str, str], dict[str, Any]] = {}
    for (kind, _), (job, item) in sorted(failed.items(), key=lambda kv: kv[1][0].created_at):
        key = (kind, str(item.get("department")), str(item.get("language")))
        group = groups.setdefault(
            key,
            {
                "kind": kind,
                "department": key[1],
                "language": key[2],
                "keys": [],
                "reasons": {},
                "last_job_at": None,
            },
        )
        group["keys"].append(item.get("key"))
        reason = str(item.get("reason") or "internal")
        group["reasons"][reason] = group["reasons"].get(reason, 0) + 1
        group["last_job_at"] = iso(job.created_at)
    out = [g | {"count": len(g["keys"]), "keys": g["keys"][:MAX_ITEMS]} for g in groups.values()]
    return {"total": sum(g["count"] for g in out), "groups": out}


async def providers_view(
    db: AsyncSession, backend: MediaBackend, values: Mapping[str, Any]
) -> dict[str, Any]:
    """What the panel shows about providers: the choice, what it resolves to now, and presence. The
    cloud video provider is listed as needing the vendor's interface details until one is connected."""
    status, now = await backend.providers(), utcnow()

    def kind_view(kind: str) -> dict[str, Any]:
        choice = values[PROVIDER_KEYS[kind]]
        return {
            "choice": choice,
            "selected": select_provider(kind, choice, status).mode,
            "cloud": {"connected": status.has(kind, CLOUD)},
            "on_prem": {"configured": status.has(kind, ON_PREM)},
        }

    video = kind_view(VIDEO)
    video["cloud"]["needs_vendor_details"] = not status.video_cloud
    return {
        "reachable": status.reachable,
        "voice": kind_view(VOICE) | {"cap": await cap_view(db, values, VOICE, now)},
        "video": video | {"cap": await cap_view(db, values, VIDEO, now)},
    }


# --- jobs -----------------------------------------------------------------------------------------------


#: Renders of these reasons are tried again (the provider may answer the next time).
RETRYABLE = frozenset({"server_error"})
RETRY_DELAYS_S = (2.0, 6.0)
PARALLEL_KEY, PACE_KEY = "media.render.max_parallel", "media.render.pace_ms"


class ProviderGate:
    """At most ``limit`` renders at once per (kind, provider), each start ``pace_s`` after the one before.
    The limit and the pace are read from the settings at every start, so a change applies to running jobs."""

    def __init__(self, clock: Any = time.monotonic, sleep: Any = asyncio.sleep) -> None:
        self.limit, self.pace_s = 2, 0.25
        self._clock, self._sleep = clock, sleep
        self._busy: dict[tuple[str, str], int] = {}
        self._next: dict[tuple[str, str], float] = {}
        self._changed = asyncio.Condition()
        #: The most renders seen at once per key (for the tests and the log).
        self.peak: dict[tuple[str, str], int] = {}

    async def acquire(self, key: tuple[str, str]) -> None:
        async with self._changed:
            await self._changed.wait_for(lambda: self._busy.get(key, 0) < max(1, self.limit))
            self._busy[key] = self._busy.get(key, 0) + 1
            self.peak[key] = max(self.peak.get(key, 0), self._busy[key])
            start = max(self._clock(), self._next.get(key, 0.0))
            self._next[key] = start + self.pace_s
        wait = start - self._clock()
        if wait > 0:
            await self._sleep(wait)

    async def release(self, key: tuple[str, str]) -> None:
        async with self._changed:
            self._busy[key] = max(0, self._busy.get(key, 0) - 1)
            self._changed.notify_all()


class MediaRunner:
    """Runs regeneration jobs in the background, one task per job, progress stored item by item; every
    render passes the :class:`ProviderGate` of its kind and provider."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        cat: Catalogue,
        backend: MediaBackend,
        *,
        gate: ProviderGate | None = None,
        retry_delays_s: Sequence[float] = RETRY_DELAYS_S,
        sleep: Any = asyncio.sleep,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.cat = cat
        self.backend = backend
        self.gate = gate or ProviderGate()
        self.retry_delays_s = tuple(retry_delays_s)
        self._sleep = sleep
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, job_id: uuid.UUID) -> None:
        task = asyncio.create_task(self.run(job_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def wait(self) -> None:
        """Until every started job has ended, for a caller that needs the outcome."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks), return_exceptions=True)

    async def stop(self) -> None:
        """Shutdown: running jobs are cancelled, not waited for (a video can take minutes). What they
        leave unfinished is marked ``interrupted`` by :meth:`recover` at the next start."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def recover(self) -> int:
        """At start: a job the last process left queued or running will never finish; mark it failed."""
        async with self.sessionmaker() as db, db.begin():
            rows = await db.execute(select(MediaJob).where(MediaJob.status.in_(("queued", "running"))))
            jobs = list(rows.scalars())
            for job in jobs:
                job.status, job.failure_reason, job.finished_at = "failed", "interrupted", utcnow()
        return len(jobs)

    async def run(self, job_id: uuid.UUID) -> None:
        try:
            await self._run(job_id)
        except Exception as exc:  # noqa: BLE001 - a job must end in a stored state, whatever broke
            logger.warning("media_job_failed", extra={"error_type": type(exc).__name__})
            async with self.sessionmaker() as db, db.begin():
                job = await db.get(MediaJob, job_id)
                if job is not None and job.status != "done":
                    job.status, job.failure_reason, job.finished_at = "failed", "internal", utcnow()

    async def _render(
        self, kind: str, provider: str, item: Mapping[str, Any], quality: str | None = None
    ) -> Rendered:
        """One item, from the wording that is active now. Media for wording that is no longer the active
        text would never be played, so it is not rendered."""
        try:
            texts = self.cat.texts(item["department"], item["language"])
        except (SafeError, KeyError):
            return Rendered.failed("text_changed")
        pair = texts.get(item["key"])
        if pair is None or pair[1].sha256 != item["clip_sha256"]:
            return Rendered.failed("text_changed")
        parsed = parse_key(item["key"])
        assert parsed is not None  # noqa: S101 - texts holds editable keys only
        source = line_source(self.cat.pack(item["department"]).items[parsed.item_id], parsed)
        key = (kind, provider)
        attempts = 0
        while True:
            attempts += 1
            await self.gate.acquire(key)
            try:
                # The expression picks the silent plate a video is made from; a clip does not use it.
                result = await self.backend.render(
                    kind,
                    provider,
                    text=pair[1].text,
                    language=item["language"],
                    expression=expression_for(source),
                    quality=quality,
                )
            finally:
                await self.gate.release(key)
            if result.ok or result.reason not in RETRYABLE or attempts > len(self.retry_delays_s):
                return dataclasses.replace(result, attempts=attempts)
            await self._sleep(self.retry_delays_s[attempts - 1])  # outside the gate: others go on

    async def _pace(self, db: AsyncSession) -> None:
        values = (await settings_store.snapshot(db)).values
        self.gate.limit = int(values.get(PARALLEL_KEY, self.gate.limit))
        self.gate.pace_s = int(values.get(PACE_KEY, round(self.gate.pace_s * 1000))) / 1000

    async def _run(self, job_id: uuid.UUID) -> None:
        async with self.sessionmaker() as db, db.begin():
            job = await db.get(MediaJob, job_id)
            if job is None or job.status != "queued":
                return
            job.status, job.started_at = "running", utcnow()
            kind, provider, quality = job.kind, job.provider, job.quality
            items = [dict(item) for item in job.items]
            await self._pace(db)
        for index, item in enumerate(items):
            result = await self._render(kind, provider, item, quality)
            items[index] = {
                **item,
                "status": "done" if result.ok else "failed",
                "reason": result.reason,
                **({"attempts": result.attempts} if result.attempts > 1 else {}),
            }
            async with self.sessionmaker() as db, db.begin():
                row = await db.get(MediaJob, job_id)
                assert row is not None  # noqa: S101 - jobs are never deleted
                row.items = list(items)
                row.done_count += result.ok
                row.failed_count += not result.ok
                if result.ok:
                    await _store_asset(db, row, item, result)
        async with self.sessionmaker() as db, db.begin():
            row = await db.get(MediaJob, job_id)
            assert row is not None  # noqa: S101
            row.finished_at = utcnow()
            if row.done_count:
                row.status = "done"
            else:
                row.status = "failed"
                row.failure_reason = next((i["reason"] for i in items if i["reason"]), "internal")
            await self.cat.refresh(db)


async def _store_asset(db: AsyncSession, job: MediaJob, item: Mapping[str, Any], result: Rendered) -> None:
    values = {
        "kind": job.kind,
        "clip_sha256": item["clip_sha256"],
        "language": item["language"],
        "provider": job.provider,
        "fingerprint": result.fingerprint,
        "bytes": result.bytes,
        "duration_ms": result.duration_ms,
        "job_id": job.id,
        "rendered_at": utcnow(),
        "quality": result.quality,
        "master": result.master,
        "audio_sha256": result.audio_sha256,
    }
    stmt = insert(MediaAsset).values(**values)
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[MediaAsset.kind, MediaAsset.clip_sha256],
            set_={k: stmt.excluded[k] for k in values if k not in ("kind", "clip_sha256")},
        )
    )
