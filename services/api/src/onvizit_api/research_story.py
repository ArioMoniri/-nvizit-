"""The pod's research read-aloud (RB-37, docs/contracts/onprem-v1.md section 4.3): the patient's own story,
read aloud sentence by sentence on the story screen and kept, in the patient's own voice, beside its sentence.

- The booth records each sentence as 16 kHz mono 16-bit WAV and holds the takes in memory. Only after the
  patient joins the research does it post them, with the withdrawal code it was just shown: research must
  be on (``research.enabled``) and the session's research consent current.
- The take is kept as recorded: the owner holds the pod's security and permissions, so no voice disguise
  runs there (owner decision 96; :func:`onvizit_api.research.research_voice`). Nothing leaves the pod.
- Files: ``research/YYYY/MM/DD/<research id>/chunks/NNN.wav`` and ``NNN.txt`` (the sentence, through the
  anonymiser with the row's identifiers). The date is the record's; the research id is random. No path or
  file names the session, the TC, the appointment or the code, and the pre-visit row's ``research_refs``
  stays empty: the withdrawal code is the only way back, as for the rest of the record (research.py).
- The keys go into the record's row before the job runs, so a withdrawal before it ends removes what it
  writes; a failed store frees the sentence for another take.
- Retention: :func:`retention_round` (the api's loop on the pod) deletes records older than
  ``research.retention_days`` with every file they name, then any dated folder older than that.
- RB-63/RB-64: with each stored take the record keeps the word times of that sentence
  (``research_word_timing``: the STT word times the booth sent, else a proportional alignment,
  :mod:`onvizit_api.research_timing`) and how far the story was read (``research_reading``: sentences
  and words read, the time taken, ``completion`` and the story word at which it stopped). Both are rows
  of the record alone (the research id, no session) and go with it on a withdrawal or at retention.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import logging
import re
import shutil
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, consent, deid, research, research_timing
from onvizit_api.anonymise import anonymise_report
from onvizit_api.booth_service import conflict, consent_required, invalid
from onvizit_api.canonical import utcnow
from onvizit_api.engine_adapter import department_code
from onvizit_api.metrics import RESEARCH_STORY_CHUNKS
from onvizit_api.models import ResearchReading, ResearchRecord, ResearchWordTiming

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService
    from onvizit_api.previsit_flow import PrevisitFlow

logger = logging.getLogger("onvizit.research")

WAV = "audio/wav"
RATE = 16000
MAX_CHUNKS = 200
#: How often the pod's retention loop runs.
RETENTION_INTERVAL_S = 6 * 3600
#: The retention loop's name in the job records (``onvizit_obs.jobruns``).
RETENTION_JOB = "research"
_CHUNK = re.compile(r"^research/\d{4}/\d{2}/\d{2}/[0-9a-f-]{36}/chunks/(\d{3})\.(wav|txt)$")
_DAY = re.compile(r"^\d{4}/\d{2}/\d{2}$")


def chunk_keys(research_id: uuid.UUID, day: dt.date, n: int) -> tuple[str, str]:
    """(transformed audio, sentence text) keys of chunk ``n`` of a record made on ``day``."""
    base = f"research/{day:%Y/%m/%d}/{research_id}/chunks/{n:03d}"
    return f"{base}.wav", f"{base}.txt"


def chunks_of(row: ResearchRecord) -> dict[int, dict[str, str]]:
    """The record's chunk keys by sentence number: ``{n: {"wav": key, "txt": key}}``."""
    out: dict[int, dict[str, str]] = {}
    for key in row.object_keys:
        m = _CHUNK.match(key)
        if m and str(row.research_id) in key:
            out.setdefault(int(m.group(1)), {})[m.group(2)] = key
    return dict(sorted(out.items()))


def _check_wav(data: bytes) -> None:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            ok = (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE) and w.getnframes() > 0
    except (wave.Error, EOFError):
        ok = False
    if not ok:
        raise invalid("invalid_audio")


def wav_ms(data: bytes) -> int:
    """The length of a checked take, in milliseconds."""
    with wave.open(io.BytesIO(data), "rb") as w:
        return int(w.getnframes() * 1000 / w.getframerate())


def parse_stt_words(raw: str | None) -> list[Any] | None:
    """The optional ``stt_words`` field of a take: the STT relay's ``words`` the booth received while the
    sentence was read (``[{"w", "start_ms", "end_ms"}]``, times from the start of the take)."""
    if raw is None or not raw.strip():
        return None
    try:
        found = json.loads(raw)
    except ValueError:
        raise invalid("invalid_words") from None
    if not isinstance(found, list) or len(found) > research_timing.MAX_STT_WORDS:
        raise invalid("invalid_words")
    return found


@dataclass(frozen=True)
class ChunkJob:
    session_id: uuid.UUID
    research_id: uuid.UUID
    n: int
    keys: tuple[str, str]
    audio: bytes
    text: str
    #: RB-64: the sentence's words, what the booth sent of the STT words and of the words read.
    words: tuple[str, ...] = ()
    stt_words: tuple[Any, ...] | None = None
    words_read: int | None = None
    #: RB-63: the story's word count per sentence (n → words), the pack code and the language.
    story_words: tuple[tuple[int, int], ...] = ()
    department: str | None = None
    language: str = "tr"


async def accept_chunk(
    flow: PrevisitFlow,
    svc: BoothService,
    db: AsyncSession,
    session_id: uuid.UUID,
    withdrawal_code: str,
    story_sha256: str,
    n: int,
    audio: bytes,
    content_type: str,
    stt_words: list[Any] | None = None,
    words_read: int | None = None,
) -> ChunkJob:
    """Checks one take and claims its sentence; the caller runs :func:`process_chunk` after commit.
    ``stt_words`` and ``words_read`` (RB-64) are optional: the STT word times of the take and how many of
    the sentence's words were read when the patient stopped mid-sentence."""
    if not (await svc._research())[0]:
        raise SafeError("research_disabled", "Araştırma katılımı şu an açık değil.", status_code=404)
    loaded = await svc.load_open(db, session_id)
    if await consent.session_for_withdrawal_code(db, withdrawal_code, svc.s.code_hasher) != session_id:
        raise SafeError("withdrawal_code_unknown", "Kod bulunamadı.", status_code=404)
    if consent.RESEARCH not in await svc.scopes(db, session_id):
        raise consent_required(consent.RESEARCH)
    if content_type.split(";")[0].strip().lower() != WAV:
        raise SafeError("unsupported_media_type", "Ses kaydı biçimi desteklenmiyor.", status_code=415)
    if len(audio) > svc.s.settings.max_audio_bytes:
        raise invalid("invalid_audio")
    _check_wav(audio)
    story = await flow.story(svc, db, session_id)
    if story["story_sha256"] != story_sha256:
        raise conflict("story_changed", "Öykünüz değişti. Lütfen yeniden dinleyin.")
    sentence = next((s for s in story["sentences"] if s["n"] == n), None)
    if sentence is None:
        raise invalid("chunk_unknown")
    text, _ = anonymise_report(str(sentence["text"]), await flow.identifiers(db, loaded))
    row = await research.find_record(db, svc.s.code_hasher, withdrawal_code, for_update=True)
    if row is None:
        raise SafeError("withdrawal_code_unknown", "Kod bulunamadı.", status_code=404)
    keys = chunk_keys(row.research_id, row.created_at, n)
    if keys[0] in row.object_keys:
        raise conflict("chunk_already_recorded")
    row.object_keys = [*row.object_keys, *keys]
    tokens = tuple(research_timing.words(str(sentence["text"])))
    return ChunkJob(
        session_id,
        row.research_id,
        n,
        keys,
        audio,
        text,
        words=tokens,
        stt_words=tuple(stt_words) if stt_words is not None else None,
        words_read=None if words_read is None else min(int(words_read), len(tokens)),
        story_words=tuple(
            (int(s["n"]), len(research_timing.words(str(s["text"])))) for s in story["sentences"]
        ),
        department=department_code(loaded.state),
        language=row.language,
    )


async def align_live(
    flow: PrevisitFlow,
    svc: BoothService,
    db: AsyncSession,
    session_id: uuid.UUID,
    story_sha256: str,
    n: int,
    duration_ms: int,
    stt_words: list[Any] | None,
    words_read: int | None,
) -> dict[str, Any]:
    """RB-64: ``{n, source, words_read, words: [{word_index, start_ms, end_ms}]}`` for the sentence being
    read, for the booth's highlight. Research must be on and the patient must have ticked the research
    line on the consent screen (the read-aloud comes before the research consent itself); nothing is kept."""
    if not (await svc._research())[0]:
        raise SafeError("research_disabled", "Araştırma katılımı şu an açık değil.", status_code=404)
    loaded = await svc.load_open(db, session_id)
    interested = any(
        e.type == "consent_given" and consent.RESEARCH in (e.payload.get("scopes") or [])
        for e in loaded.events
    )
    if not interested:
        raise consent_required(consent.RESEARCH)
    story = await flow.story(svc, db, session_id)
    if story["story_sha256"] != story_sha256:
        raise conflict("story_changed", "Öykünüz değişti. Lütfen yeniden dinleyin.")
    sentence = next((s for s in story["sentences"] if s["n"] == n), None)
    if sentence is None:
        raise invalid("chunk_unknown")
    source, read, timed = research_timing.align(
        research_timing.words(str(sentence["text"])), duration_ms, stt_words, words_read
    )
    return {"n": n, "source": source, "words_read": read, "words": timed}


async def _release(services: Any, job: ChunkJob) -> None:
    for key in job.keys:
        await services.storage.delete(key)
    async with services.sessionmaker() as db, db.begin():
        row = await db.get(ResearchRecord, job.research_id, with_for_update=True)
        if row is not None:
            row.object_keys = [k for k in row.object_keys if k not in job.keys]


async def _deidentified(services: Any, text: str) -> str | None:
    """The sentence through the hospital's de-identification service when one is set (``research.deid_*``);
    None when the service failed, so the sentence is not kept as it was."""
    if services.live is None:
        return text
    try:
        return await deid.deidentify(services.http, await services.live.get(), text)
    except deid.DeidError as exc:
        logger.warning("research_story_deid_failed code=%s", exc.code)
        return None


async def process_chunk(services: Any, job: ChunkJob) -> None:
    """After the upload is answered: the take (:func:`research.research_voice`), then the two files."""
    wav_key, txt_key = job.keys
    try:
        text = await _deidentified(services, job.text)
        if text is None:
            await _release(services, job)
            RESEARCH_STORY_CHUNKS.labels(outcome="omitted_text").inc()
            return
        out, _, reason = await research.research_voice(services, job.audio, WAV, answer_type=WAV)
        if out is None:
            await _release(services, job)
            RESEARCH_STORY_CHUNKS.labels(outcome="omitted_audio").inc()
            logger.warning("research_story_chunk_omitted reason=%s", reason)
            return
        await services.storage.put(wav_key, out, WAV)
        await services.storage.put(txt_key, text.encode(), "text/plain; charset=utf-8")
        async with services.sessionmaker() as db, db.begin():
            row = await db.get(ResearchRecord, job.research_id, with_for_update=True)
            if row is None or consent.RESEARCH not in await consent.current_scopes(db, job.session_id):
                for key in job.keys:  # withdrawn while the take was stored: nothing of it stays
                    await services.storage.delete(key)
                if row is not None:
                    row.object_keys = [k for k in row.object_keys if k not in job.keys]
                RESEARCH_STORY_CHUNKS.labels(outcome="withdrawn").inc()
                return
            await _keep_timing(db, job, row)
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub="api",
                actor_realm="system",
                action="research.story_chunk_stored",
                target_type="research_record",
                target_id=str(job.research_id),
                details={"n": job.n, "bytes": len(out)},
            )
        RESEARCH_STORY_CHUNKS.labels(outcome="stored").inc()
    except Exception as exc:  # noqa: BLE001 - background job: log without PHI, never raise
        RESEARCH_STORY_CHUNKS.labels(outcome="failed").inc()
        logger.warning("research_story_chunk_failed error=%s", type(exc).__name__)
        try:
            await _release(services, job)
        except Exception as exc2:  # noqa: BLE001
            logger.warning("research_story_chunk_cleanup_failed error=%s", type(exc2).__name__)


# ---------------------------------------------------------------- word timings and reading (RB-63, RB-64)


async def _keep_timing(db: AsyncSession, job: ChunkJob, row: ResearchRecord) -> None:
    """The take's word times and the record's reading so far, in the transaction that keeps the take."""
    duration = wav_ms(job.audio)
    source, read, timed = research_timing.align(job.words, duration, job.stt_words, job.words_read)
    db.add(
        ResearchWordTiming(
            research_id=job.research_id,
            n=job.n,
            source=source,
            duration_ms=duration,
            words_total=len(job.words),
            words_read=read,
            words=timed,
        )
    )
    await db.flush()
    await refresh_reading(db, job.research_id, job.story_words, job.department, row.language, row.created_at)


async def refresh_reading(
    db: AsyncSession,
    research_id: uuid.UUID,
    story_words: tuple[tuple[int, int], ...],
    department: str | None,
    language: str,
    day: dt.date,
) -> ResearchReading:
    """Recount how far the story was read: complete when every sentence was read to its end in order;
    otherwise the story word (counted from 0) at which the reading stopped."""
    takes = {
        t.n: t
        for t in (
            await db.execute(select(ResearchWordTiming).where(ResearchWordTiming.research_id == research_id))
        ).scalars()
    }
    reached, complete = 0, True
    for n, total in sorted(story_words):
        take = takes.get(n)
        if take is None:
            complete = False
            break
        reached += min(take.words_read, total)
        if take.words_read < total:
            complete = False
            break
    reading = await db.get(ResearchReading, research_id, with_for_update=True)
    if reading is None:
        reading = ResearchReading(research_id=research_id, read_on=day)
        db.add(reading)
    reading.department = department
    reading.language = language
    reading.sentences_total = len(story_words)
    reading.words_total = sum(total for _, total in story_words)
    reading.sentences_read = len(takes)
    reading.words_read = sum(t.words_read for t in takes.values())
    reading.duration_ms = sum(t.duration_ms for t in takes.values())
    reading.completion = "complete" if complete and story_words else "incomplete"
    reading.stopped_at_word = None if reading.completion == "complete" else reached
    await db.flush()
    return reading


async def timings_of(db: AsyncSession, research_id: uuid.UUID) -> dict[int, dict[str, Any]]:
    """The stored word times of a record by sentence: ``{n: {source, duration_ms, words_read, words}}``."""
    rows = (
        await db.execute(
            select(ResearchWordTiming)
            .where(ResearchWordTiming.research_id == research_id)
            .order_by(ResearchWordTiming.n)
        )
    ).scalars()
    return {
        t.n: {
            "source": t.source,
            "duration_ms": t.duration_ms,
            "words_total": t.words_total,
            "words_read": t.words_read,
            "words": list(t.words),
        }
        for t in rows
    }


# ---------------------------------------------------------------- retention


def _old_days(root: Path, cutoff: dt.date) -> list[Path]:
    """Day folders ``research/YYYY/MM/DD`` older than ``cutoff``."""
    base = root / "research"
    out = []
    for day in base.glob("[0-9][0-9][0-9][0-9]/[0-9][0-9]/[0-9][0-9]"):
        rel = day.relative_to(base).as_posix()
        try:
            when = dt.date.fromisoformat(rel.replace("/", "-"))
        except ValueError:
            continue
        if _DAY.match(rel) and day.is_dir() and when < cutoff:
            out.append(day)
    return out


def _prune(root: Path, cutoff: dt.date) -> int:
    removed = 0
    for day in _old_days(root, cutoff):
        shutil.rmtree(day)
        removed += 1
    base = root / "research"
    for folder in sorted(base.glob("[0-9][0-9][0-9][0-9]/[0-9][0-9]"), reverse=True) + sorted(
        base.glob("[0-9][0-9][0-9][0-9]")
    ):
        if folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
    return removed


async def retention_round(services: Any, today: dt.date | None = None) -> int:
    """Delete the research records older than ``research.retention_days`` and every dated folder past it.
    Returns the number of records deleted; nothing when the period is not set."""
    live = services.live
    days = (await live.get())["research.retention_days"] if live is not None else None
    if days is None:
        days = services.settings.research_retention_days
    if days is None:
        return 0
    today = today or utcnow().date()
    async with services.sessionmaker() as db, db.begin():
        removed = await research.purge_expired_records(db, services.storage, days, today)
    root = getattr(services.storage, "root", None)
    if root is not None:
        await asyncio.to_thread(_prune, Path(root), today - dt.timedelta(days=days))
    return removed


async def run_retention(services: Any) -> None:
    """The retention loop of the api process (on-prem profile). Each round's end is recorded
    (``services.jobs``, job ``research``) for the ``retention.research`` check of ``onvizitctl health``."""
    while True:
        try:
            removed = await retention_round(services)
        except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
            logger.warning("research_retention_round_failed error=%s", type(exc).__name__)
            services.jobs.record(RETENTION_JOB, interval_s=RETENTION_INTERVAL_S, error=exc)
        else:
            services.jobs.record(RETENTION_JOB, interval_s=RETENTION_INTERVAL_S, counts={"deleted": removed})
        await asyncio.sleep(RETENTION_INTERVAL_S)
