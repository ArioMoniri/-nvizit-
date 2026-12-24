"""Research data: temporary raw intake audio and anonymised research records.

A research record is never linked to a session: random research id, no session id, no names or
protocol number, date only. The withdrawal code (domain-separated keyed hash, :mod:`onvizit_api.codehash`)
is the only way back to it.
In the cloud, raw intake audio never enters ``research/``; only voice-converted audio from
services/inference does. The pod keeps the patient's original voice (owner decision 96: the owner holds the
security and permissions there), in the booth's own format, and never calls a voice lane
(:func:`research_voice`).

The row is created with the research answer (no objects yet) and filled by the background job, so the
read-aloud passage, which the booth records after the answer, always finds its record by the code.
The passage's raw audio is held in memory only until it is converted (cloud) or kept as it is (pod).
"""

from __future__ import annotations

import json
import logging
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, codehash, consent, deid
from onvizit_api.anonymise import ANONYMISER_VERSION, anonymise_report
from onvizit_api.canonical import utcnow
from onvizit_api.codehash import CodeHasher
from onvizit_api.engine_adapter import department_code, get, to_plain, triage_of
from onvizit_api.metrics import INTAKE_RECORDINGS, RESEARCH_PASSAGES, RESEARCH_RECORDS
from onvizit_api.models import IntakeRecording, ResearchRecord
from onvizit_api.storage import ObjectStorage
from onvizit_api.vault import has_text_ref, parse_text_ref

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService, Loaded

logger = logging.getLogger("onvizit.research")

INTAKE_TTL = timedelta(hours=24)
AUDIO_TYPES = ("audio/webm", "audio/ogg")
# onvizit_protocols.dsl.PackSpec accepts dsl_version 2 only.
DSL_VERSION = 2
RECORD_SCHEMA = "onvizit.research_record.v1"
PASSAGE_SCHEMA = "onvizit.research_passage.v1"
MP3 = "audio/mpeg"
#: File extension of each audio type a research record keeps.
EXTENSIONS = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav", MP3: "mp3"}
#: ``anonymisation.voice`` of a record whose audio is the patient's own voice (the pod).
ORIGINAL_VOICE = "original"


def keeps_original_voice(settings: Any) -> bool:
    """The pod stores the patient's original voice (owner decision 96); the cloud converts it."""
    return getattr(settings, "deployment", "cloud") == "onprem"


async def research_voice(
    services: Any, audio: bytes, content_type: str, answer_type: str = MP3
) -> tuple[bytes | None, str, str]:
    """(audio, its media type, reason) of one take for research. The pod answers the take itself with
    reason ``original``, without any call; the cloud has it voice-converted (``ok``) or answers None."""
    media = content_type.split(";", 1)[0].strip().lower()
    if keeps_original_voice(services.settings):
        return audio, media, ORIGINAL_VOICE
    out, reason = await services.inference.anonymise_voice(audio, content_type, answer_type=answer_type)
    return out, answer_type, reason


async def find_record(
    db: AsyncSession, hasher: CodeHasher, code: str, *, for_update: bool = False
) -> ResearchRecord | None:
    """The record behind ``code``, whichever hash scheme it is stored under (keyed, or written before G6
    was fixed: unkeyed or wrapped). Each scheme only matches its own hash."""
    candidates = await codehash.record_candidates(hasher, code)
    match = or_(
        *(
            and_(ResearchRecord.code_hash_scheme == scheme, ResearchRecord.withdrawal_code_sha256 == value)
            for scheme, value in candidates.items()
        )
    )
    query = select(ResearchRecord).where(match).limit(1)
    if for_update:
        query = query.with_for_update()
    return (await db.execute(query)).scalar_one_or_none()


async def wrap_legacy_hashes(db: AsyncSession, hasher: CodeHasher, limit: int = 500) -> int:
    """Re-key records still holding an unkeyed code hash (written before G6 was fixed) without the code:
    the stored hash is replaced by an HMAC of it. Idempotent; the daily audit job runs it."""
    query = (
        select(ResearchRecord)
        .where(ResearchRecord.code_hash_scheme == codehash.SCHEME_SHA256)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    rows = list((await db.execute(query)).scalars())
    for row in rows:
        row.withdrawal_code_sha256 = await codehash.wrap_legacy(hasher, row.withdrawal_code_sha256)
        row.code_hash_scheme = codehash.SCHEME_WRAPPED
    await db.flush()
    return len(rows)


def coded_answers(state: Any) -> dict[str, Any]:
    """Coded values from the replayed state; vaulted free text (txt_ references) is not coded."""
    out: dict[str, Any] = {}
    for item_id, entry in (to_plain(get(state, "answers")) or {}).items():
        value = entry.get("value") if isinstance(entry, dict) and "value" in entry else entry
        if has_text_ref(value):
            continue
        if value in (None, "not_understood"):
            continue
        out[str(item_id)] = value
    return out


def free_text_refs(state: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    for item_id, entry in (to_plain(get(state, "answers")) or {}).items():
        value = entry.get("value") if isinstance(entry, dict) and "value" in entry else entry
        if has_text_ref(value):
            out[str(item_id)] = value
    return out


# ---------------------------------------------------------------- intake audio


async def intake_for_session(db: AsyncSession, session_id: uuid.UUID) -> list[IntakeRecording]:
    rows = await db.execute(
        select(IntakeRecording)
        .where(IntakeRecording.session_id == session_id)
        .order_by(IntakeRecording.created_at, IntakeRecording.id)
    )
    return list(rows.scalars())


async def delete_intake(
    db: AsyncSession, storage: ObjectStorage, rows: list[IntakeRecording], outcome: str = "deleted"
) -> int:
    for row in rows:
        await storage.delete(row.object_key)
    if rows:
        await db.execute(delete(IntakeRecording).where(IntakeRecording.id.in_([r.id for r in rows])))
        INTAKE_RECORDINGS.labels(outcome=outcome).inc(len(rows))
    return len(rows)


async def delete_session_intake(db: AsyncSession, storage: ObjectStorage, session_id: uuid.UUID) -> int:
    return await delete_intake(db, storage, await intake_for_session(db, session_id))


async def purge_intake(db: AsyncSession, storage: ObjectStorage, now: datetime | None = None) -> int:
    """Delete raw intake audio older than 24 h (called at session creation)."""
    cutoff = (now or utcnow()) - INTAKE_TTL
    stale = select(IntakeRecording).where(IntakeRecording.created_at < cutoff)
    rows = list((await db.execute(stale.with_for_update(skip_locked=True))).scalars())
    return await delete_intake(db, storage, rows, "purged")


# ---------------------------------------------------------------- research records


@dataclass(frozen=True)
class ResearchJob:
    session_id: uuid.UUID
    agree: bool
    research_id: uuid.UUID | None = None
    code_hash: str | None = None
    terms_version: str | None = None


async def build_record(
    booth: BoothService, db: AsyncSession, loaded: Loaded, job: ResearchJob
) -> dict[str, Any]:
    idents = await booth.known_identifiers(db, loaded)
    vault = booth.s.vault
    hits: Counter[str] = Counter()

    def anonymise(text: str) -> str:
        out, found = anonymise_report(text, idents)
        hits.update(found)
        return out

    narrative: list[str] = []
    for e in loaded.events:
        ref = parse_text_ref(e.payload.get("text_ref")) if e.type == "narrative_submitted" else None
        if ref is not None:
            narrative.append(anonymise(str(await vault.get(db, ref))))
    answers = {
        item_id: anonymise(str(await vault.resolve_refs(db, ref)))
        for item_id, ref in free_text_refs(loaded.state).items()
    }
    summary = await booth.summary(db, loaded.session_id, loaded)
    language = booth.language_of(loaded)
    readback = str(summary.get("readback_text_tr") or "")
    out = {
        "schema": RECORD_SCHEMA,
        "research_id": str(job.research_id),
        "created_at": utcnow().date().isoformat(),
        "department": department_code(loaded.state),
        "pack_hash": booth.model_version(loaded),
        "dsl_version": DSL_VERSION,
        "triage_level": triage_of(loaded.state)["level"],
        "terms_version": job.terms_version,
        "transcript": {"narrative": narrative, "free_text_answers": answers},
        "coded_answers": coded_answers(loaded.state),
        # Narrative, free-text answers, audio and the read-back are in this language.
        "language": language,
    }
    # The patient's read-back: ``summary_text_tr`` for Turkish sessions, ``summary_text`` otherwise.
    out["summary_text_tr" if language == "tr" else "summary_text"] = anonymise(readback)
    # Which redactions ran (counts per rule, never the matched text); ``voice`` is set once the audio
    # is converted (research.store).
    out["anonymisation"] = {"version": ANONYMISER_VERSION, "text_redactions": dict(sorted(hits.items()))}
    if booth.s.live is not None and deid.enabled(values := await booth.s.live.get()):
        await _deidentify_record(booth.s.http, values, out)
    return out


async def _deidentify_record(http: Any, values: dict[str, Any], out: dict[str, Any]) -> None:
    """Every text of the record through the hospital's de-identification service (``research.deid_*``).
    One failure leaves every text of the record out: none is kept as it was."""
    transcript = out["transcript"]
    summary_key = "summary_text_tr" if "summary_text_tr" in out else "summary_text"
    try:
        narrative = [await deid.deidentify(http, values, t) for t in transcript["narrative"]]
        free = transcript["free_text_answers"]
        answers = {k: await deid.deidentify(http, values, t) for k, t in free.items()}
        summary = await deid.deidentify(http, values, out[summary_key])
    except deid.DeidError as exc:
        logger.warning("research_record_deid_failed code=%s", exc.code)
        out["transcript"] = {"narrative": [], "free_text_answers": {}}
        out[summary_key] = ""
        out["anonymisation"]["service"] = "failed"
        return
    out["transcript"] = {"narrative": narrative, "free_text_answers": answers}
    out[summary_key] = summary
    out["anonymisation"]["service"] = "applied"


async def _convert_audio(
    booth: BoothService, research_id: uuid.UUID, clips: list[tuple[str, str]]
) -> tuple[list[str], str | None]:
    """Every clip for research (:func:`research_voice`) or none. Returns (stored keys, omission reason)."""
    if not clips:
        return [], "no_recordings"
    storage = booth.s.storage
    stored: list[str] = []
    for n, (key, content_type) in enumerate(clips, start=1):
        audio, media, reason = await research_voice(booth.s, await storage.get(key), content_type)
        if audio is None:
            for k in stored:
                await storage.delete(k)
            return [], reason
        out = f"research/{research_id}/audio/{n:03d}.{EXTENSIONS.get(media, 'bin')}"
        await storage.put(out, audio, media)
        stored.append(out)
    return stored, None


async def process(booth: BoothService, job: ResearchJob) -> None:
    """Runs after the research answer is committed. Raw intake audio is deleted in every case."""
    services = booth.s
    try:
        if job.agree and job.research_id is not None and job.code_hash is not None:
            await _store(booth, job, job.research_id)
    except Exception as exc:  # noqa: BLE001 - background job: log without PHI, never raise
        RESEARCH_RECORDS.labels(outcome="failed").inc()
        logger.warning("research_record_failed error=%s", type(exc).__name__)
        if job.research_id is not None:
            try:
                await _discard(services, job.research_id)
            except Exception as exc2:  # noqa: BLE001
                logger.warning("research_discard_failed error=%s", type(exc2).__name__)
    try:
        async with services.sessionmaker() as db, db.begin():
            await delete_session_intake(db, services.storage, job.session_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("intake_delete_failed error=%s", type(exc).__name__)


async def _store(booth: BoothService, job: ResearchJob, research_id: uuid.UUID) -> None:
    services = booth.s
    record_key = f"research/{research_id}/record.json"
    async with services.sessionmaker() as db, db.begin():
        row = await db.get(ResearchRecord, research_id)
        if row is None or record_key in row.object_keys:
            return  # withdrawn (or never answered here), or already built
        loaded = await booth.load(db, job.session_id)
        record = await build_record(booth, db, loaded, job)
        language = record["language"]
        clips = [(r.object_key, r.content_type) for r in await intake_for_session(db, job.session_id)]
    audio, reason = await _convert_audio(booth, research_id, clips)
    record["audio"] = audio if reason is None else {"omitted": reason}
    voice = ORIGINAL_VOICE if keeps_original_voice(services.settings) else "converted"
    record["anonymisation"]["voice"] = voice if reason is None else reason
    keys = [*audio, record_key]
    await services.storage.put(
        record_key, json.dumps(record, ensure_ascii=False, sort_keys=True).encode(), "application/json"
    )
    async with services.sessionmaker() as db, db.begin():
        row = await db.get(ResearchRecord, research_id, with_for_update=True)
        withdrawn = consent.RESEARCH not in await consent.current_scopes(db, job.session_id)
        if row is None or withdrawn:
            # withdrawn while the record was being built: nothing of it stays
            for key in [*keys, *(row.object_keys if row is not None else [])]:
                await services.storage.delete(key)
            if row is not None:
                await db.delete(row)
            return
        row.object_keys = [*row.object_keys, *keys]
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub="api",
            actor_realm="system",
            action="research.record_stored",
            target_type="research_record",
            target_id=str(research_id),
            details={"audio_clips": len(audio), "audio_omitted": reason, "language": language},
        )
    RESEARCH_RECORDS.labels(outcome="stored" if audio else "omitted_audio").inc()


async def _discard(services: Any, research_id: uuid.UUID) -> None:
    """A record that could not be built is removed with every object stored for it."""
    async with services.sessionmaker() as db, db.begin():
        row = await db.get(ResearchRecord, research_id, with_for_update=True)
        if row is None:
            return
        for key in row.object_keys:
            await services.storage.delete(key)
        await db.delete(row)


def placeholder(
    research_id: uuid.UUID, code_hash: str, language: str, is_test: bool = False
) -> ResearchRecord:
    """The record's row, written with the research answer; the background job adds its objects.
    ``code_hash`` is the keyed hash (:func:`onvizit_api.codehash.record_hash`)."""
    return ResearchRecord(
        research_id=research_id,
        withdrawal_code_sha256=code_hash,
        code_hash_scheme=codehash.SCHEME_HMAC,
        object_keys=[],
        created_at=utcnow().date(),
        language=language,
        is_test=is_test,
    )


# ---------------------------------------------------------------- read-aloud passage


@dataclass(frozen=True)
class PassageJob:
    session_id: uuid.UUID
    research_id: uuid.UUID
    passage_id: str
    passage_version: str
    language: str
    terms_version: str | None
    duration_ms: int | None
    audio: bytes
    content_type: str


def passage_keys(research_id: uuid.UUID, media: str = MP3) -> tuple[str, str]:
    """(audio, metadata) keys of a record's passage: MP3 in the cloud, the booth's own format on the pod."""
    base = f"research/{research_id}/passage"
    return f"{base}/audio.{EXTENSIONS.get(media, 'bin')}", f"{base}/passage.json"


async def reserve_passage(db: AsyncSession, code: str, hasher: CodeHasher) -> uuid.UUID | None:
    """Claims the passage slot of the record behind ``code`` (one passage per record).

    Returns the research id, or None when the record is gone. The metadata key goes into the row
    at once, so a withdrawal before the job ends deletes whatever the job writes. A record still
    stored under an old hash scheme is re-hashed with the keyed hash of the code here (G6)."""
    row = await find_record(db, hasher, code, for_update=True)
    if row is None:
        return None
    if row.code_hash_scheme != codehash.SCHEME_HMAC:
        row.withdrawal_code_sha256 = await codehash.record_hash(hasher, code)
        row.code_hash_scheme = codehash.SCHEME_HMAC
    _, meta_key = passage_keys(row.research_id)
    if meta_key in row.object_keys:
        raise PassageTaken
    row.object_keys = [*row.object_keys, meta_key]
    return row.research_id


class PassageTaken(Exception):
    """The record already has its passage."""


async def process_passage(booth: BoothService, job: PassageJob) -> None:
    """Runs after the upload is answered: voice conversion, then storage under the research id."""
    services = booth.s
    original = keeps_original_voice(services.settings)
    audio_key, meta_key = passage_keys(job.research_id, job.content_type if original else MP3)
    try:
        mp3, media, reason = await research_voice(services, job.audio, job.content_type)
        if mp3 is not None:
            await services.storage.put(audio_key, mp3, media)
        meta = {
            "schema": PASSAGE_SCHEMA,
            "kind": "passage",
            "research_id": str(job.research_id),
            "created_at": utcnow().date().isoformat(),
            "passage_id": job.passage_id,
            "passage_version": job.passage_version,
            "language": job.language,
            "terms_version": job.terms_version,
            "duration_ms": job.duration_ms,
            "audio": audio_key if mp3 is not None else {"omitted": reason},
        }
        await services.storage.put(
            meta_key, json.dumps(meta, ensure_ascii=False, sort_keys=True).encode(), "application/json"
        )
        async with services.sessionmaker() as db, db.begin():
            row = await db.get(ResearchRecord, job.research_id, with_for_update=True)
            scopes = await consent.current_scopes(db, job.session_id)
            if row is None or not {consent.RESEARCH, consent.RESEARCH_PASSAGE} <= scopes:
                # withdrawn while the passage was converted: nothing of it stays
                for key in (audio_key, meta_key):
                    await services.storage.delete(key)
                if row is not None:
                    row.object_keys = [k for k in row.object_keys if k not in (audio_key, meta_key)]
                RESEARCH_PASSAGES.labels(outcome="withdrawn").inc()
                return
            if mp3 is not None:
                row.object_keys = [*row.object_keys, audio_key]
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub="api",
                actor_realm="system",
                action="research.passage_stored",
                target_type="research_record",
                target_id=str(job.research_id),
                details={
                    "passage_id": job.passage_id,
                    "passage_version": job.passage_version,
                    "audio_omitted": None if mp3 is not None else reason,
                    "language": job.language,
                },
            )
        RESEARCH_PASSAGES.labels(outcome="stored" if mp3 is not None else "omitted_audio").inc()
    except Exception as exc:  # noqa: BLE001 - background job: log without PHI, never raise
        RESEARCH_PASSAGES.labels(outcome="failed").inc()
        logger.warning("research_passage_failed error=%s", type(exc).__name__)
        try:
            for key in (audio_key, meta_key):
                await services.storage.delete(key)
            async with services.sessionmaker() as db, db.begin():
                row = await db.get(ResearchRecord, job.research_id, with_for_update=True)
                if row is not None:  # free the slot: the booth may send the passage again
                    row.object_keys = [k for k in row.object_keys if k not in (audio_key, meta_key)]
        except Exception as exc2:  # noqa: BLE001
            logger.warning("research_passage_cleanup_failed error=%s", type(exc2).__name__)


async def purge_expired_records(
    db: AsyncSession, storage: ObjectStorage, retention_days: int | None, today: date | None = None
) -> int:
    """Delete research records past the retention period (ONVIZIT_RESEARCH_RETENTION_DAYS); none when
    the period is not set. Called at session creation, like :func:`purge_intake`."""
    if retention_days is None:
        return 0
    cutoff = (today or utcnow().date()) - timedelta(days=retention_days)
    query = select(ResearchRecord).where(ResearchRecord.created_at < cutoff).with_for_update(skip_locked=True)
    rows = list((await db.execute(query)).scalars())
    for row in rows:
        for key in row.object_keys:
            await storage.delete(key)
        await db.delete(row)
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub="api",
            actor_realm="system",
            action="research.record_expired",
            target_type="research_record",
            target_id=str(row.research_id),
            details={"objects_deleted": len(row.object_keys), "retention_days": retention_days},
        )
    if rows:
        RESEARCH_RECORDS.labels(outcome="expired").inc(len(rows))
    return len(rows)


async def withdraw_record(db: AsyncSession, storage: ObjectStorage, code: str, hasher: CodeHasher) -> bool:
    row = await find_record(db, hasher, code)
    if row is None:
        return False
    for key in row.object_keys:
        await storage.delete(key)
    research_id = row.research_id
    await db.delete(row)
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub="patient_code",
        actor_realm="booth",
        action="research.record_withdrawn",
        target_type="research_record",
        target_id=str(research_id),
        details={"objects_deleted": len(row.object_keys)},
    )
    return True
