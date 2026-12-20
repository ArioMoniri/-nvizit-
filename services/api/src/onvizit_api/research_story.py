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
"""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import logging
import re
import shutil
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from onvizit_obs import SafeError
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, consent, deid, research
from onvizit_api.anonymise import anonymise_report
from onvizit_api.booth_service import conflict, consent_required, invalid
from onvizit_api.canonical import utcnow
from onvizit_api.metrics import RESEARCH_STORY_CHUNKS
from onvizit_api.models import ResearchRecord

if TYPE_CHECKING:
    from onvizit_api.booth_service import BoothService
    from onvizit_api.previsit_flow import PrevisitFlow

logger = logging.getLogger("onvizit.research")

WAV = "audio/wav"
RATE = 16000
MAX_CHUNKS = 200
#: How often the pod's retention loop runs.
RETENTION_INTERVAL_S = 6 * 3600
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


@dataclass(frozen=True)
class ChunkJob:
    session_id: uuid.UUID
    research_id: uuid.UUID
    n: int
    keys: tuple[str, str]
    audio: bytes
    text: str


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
) -> ChunkJob:
    """Checks one take and claims its sentence; the caller runs :func:`process_chunk` after commit."""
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
    return ChunkJob(session_id, row.research_id, n, keys, audio, text)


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
    """The retention loop of the api process (on-prem profile)."""
    while True:
        try:
            await retention_round(services)
        except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
            logger.warning("research_retention_round_failed error=%s", type(exc).__name__)
        await asyncio.sleep(RETENTION_INTERVAL_S)
