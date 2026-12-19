"""Batch download of the research corpus (ops "Araştırma" screen): one ZIP archive with the
voice-converted clips, the anonymised transcript chunks and a manifest.

- Access is the single read's (routes_internal: the admin role; a corpus whose consent check fails
  serves nothing). The selection is checked and audited before the first byte leaves.
- Only objects of the known shapes go in (``audio/NNN.mp3``, ``passage/audio.mp3``); the transcript is the
  single read's, passed through the anonymiser once more.
- File names and the manifest carry the random research id, dates, lengths and hashes: no name, no
  identity or protocol number, no session, no staff user.
- The archive is produced one object at a time, so memory does not grow with the selection. A record
  whose files are gone when its turn comes (withdrawn meanwhile) is left out and named in ``omitted``.
"""

from __future__ import annotations

import hashlib
import json
import logging
import zipfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from onvizit_api import research_corpus
from onvizit_api.models import ResearchRecord
from onvizit_api.storage import ObjectStorage

logger = logging.getLogger("onvizit.research")

MANIFEST_SCHEMA = "onvizit.research_batch.v1"
TRANSCRIPT_SCHEMA = "onvizit.research_transcript.v1"

_BITRATES = {  # kbit/s by (MPEG-1?, layer)
    (True, 1): (0, 32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (True, 2): (0, 32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (True, 3): (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (False, 1): (0, 32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    (False, 2): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (False, 3): (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}
_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}


def _frame(data: bytes, pos: int) -> tuple[int, int, int] | None:
    """(frame length, samples, sample rate) of the MPEG audio frame header at ``pos``, or None."""
    if pos + 4 > len(data) or data[pos] != 0xFF or data[pos + 1] & 0xE0 != 0xE0:
        return None
    version = (data[pos + 1] >> 3) & 3  # 3: MPEG-1, 2: MPEG-2, 0: MPEG-2.5
    layer = 4 - ((data[pos + 1] >> 1) & 3)
    bitrate_index = data[pos + 2] >> 4
    rate_index = (data[pos + 2] >> 2) & 3
    if version == 1 or layer == 4 or bitrate_index in (0, 15) or rate_index == 3:
        return None
    mpeg1 = version == 3
    bitrate = _BITRATES[(mpeg1, layer)][bitrate_index] * 1000
    rate = _RATES[version][rate_index]
    padding = (data[pos + 2] >> 1) & 1
    if layer == 1:
        return (12 * bitrate // rate + padding) * 4, 384, rate
    samples = 1152 if layer == 2 or mpeg1 else 576
    return samples // 8 * bitrate // rate + padding, samples, rate


def mp3_duration_ms(data: bytes) -> int | None:
    """Length of an MP3 clip from its frame headers; None when no audio frame is found."""
    pos = 0
    if data[:3] == b"ID3" and len(data) >= 10:
        size = (data[6] & 0x7F) << 21 | (data[7] & 0x7F) << 14 | (data[8] & 0x7F) << 7 | (data[9] & 0x7F)
        pos = 10 + size
    seconds = 0.0
    frames = 0
    while pos + 4 <= len(data):
        found = _frame(data, pos)
        if found is None or found[0] < 4:
            if frames:  # trailing tag or cut-off: the frames so far are the clip
                break
            pos = data.find(b"\xff", pos + 1)
            if pos < 0:
                break
            continue
        length, samples, rate = found
        seconds += samples / rate
        frames += 1
        pos += length
    return round(seconds * 1000) if frames else None


@dataclass(frozen=True)
class Selection:
    """What the operator asked for: a list of records or a span of days (never both)."""

    mode: str  # "ids" | "date_range"
    requested: int | None = None
    date_from: date | None = None
    date_to: date | None = None

    def as_dict(self) -> dict[str, Any]:
        if self.mode == "ids":
            return {"mode": "ids", "requested": self.requested}
        return {
            "mode": "date_range",
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
        }


def clip_labels(row: ResearchRecord) -> list[str]:
    """The clips a record contributes: ``001``.. and ``passage``."""
    labels = [k.rsplit("/", 1)[1][:-4] for k in research_corpus.audio_keys(row)]
    return [*labels, "passage"] if research_corpus.passage_audio_key(row) else labels


def included(rows: list[ResearchRecord]) -> list[dict[str, Any]]:
    """The audit entry's list of what a download holds (ids and clip labels only)."""
    return [{"research_id": str(r.research_id), "clips": clip_labels(r), "transcript": True} for r in rows]


def chunks(transcript: dict[str, Any]) -> list[dict[str, Any]]:
    """The transcript as numbered pieces: narrative turns, free-text answers, the read-back summary."""
    out: list[dict[str, Any]] = [{"kind": "narrative", "text": t} for t in transcript["narrative"]]
    out += [
        {"kind": "free_text_answer", "item_id": k, "text": v}
        for k, v in transcript["free_text_answers"].items()
    ]
    if transcript["summary_text"]:
        out.append({"kind": "summary", "text": transcript["summary_text"]})
    return [{"index": n, **c} for n, c in enumerate(out, start=1)]


def _as_text(pieces: list[dict[str, Any]]) -> str:
    lines = []
    for c in pieces:
        head = f"[{c['index']}] {c['kind']}" + (f" {c['item_id']}" if "item_id" in c else "")
        lines.append(f"{head}\n{c['text']}\n")
    return "\n".join(lines)


class _Sink:
    """Where the ZIP writer puts its bytes; drained after every file. Not seekable on purpose, so the
    writer never goes back (sizes and checksums follow each file)."""

    def __init__(self) -> None:
        self._parts: list[bytes] = []

    def write(self, data: bytes) -> int:
        self._parts.append(bytes(data))
        return len(data)

    def flush(self) -> None:
        return None

    def drain(self) -> bytes:
        out = b"".join(self._parts)
        self._parts.clear()
        return out


class _Archive:
    def __init__(self, at: datetime) -> None:
        self.sink = _Sink()
        self.zip = zipfile.ZipFile(self.sink, "w", allowZip64=True)  # type: ignore[arg-type]
        self._stamp = (max(at.year, 1980), at.month, at.day, at.hour, at.minute, at.second)

    def add(self, path: str, data: bytes, *, compress: bool) -> dict[str, Any]:
        info = zipfile.ZipInfo(path, self._stamp)
        # MP3 is already compressed; text shrinks well
        info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
        info.external_attr = 0o600 << 16
        self.zip.writestr(info, data)
        return {"path": path, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


async def _passage_length(storage: ObjectStorage, row: ResearchRecord) -> int | None:
    """The length the booth recorded for the passage (passage.json), when the clip's frames give none."""
    meta_key = f"research/{row.research_id}/passage/passage.json"
    if meta_key not in row.object_keys:
        return None
    try:
        value = json.loads(await storage.get(meta_key)).get("duration_ms")
    except Exception:  # noqa: BLE001 - metadata only: the clip still goes out
        return None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def stream(
    storage: ObjectStorage, rows: list[ResearchRecord], selection: Selection, at: datetime
) -> AsyncIterator[bytes]:
    """The archive, piece by piece: per record its transcript (JSON, text) and clips, then the manifest."""
    archive = _Archive(at)
    records: list[dict[str, Any]] = []
    omitted: list[dict[str, Any]] = []
    for row in rows:
        rid = str(row.research_id)
        base = f"records/{rid}"
        try:
            record = json.loads(await storage.get(f"research/{rid}/record.json"))
            clips = [(label, await _clip(storage, row, label)) for label in clip_labels(row)]
        except Exception as exc:  # noqa: BLE001 - gone or unreadable now: nothing of the record goes out
            logger.warning("research_batch_record_omitted error=%s", type(exc).__name__)
            omitted.append({"research_id": rid, "reason": "record_gone"})
            continue
        item = research_corpus.Item(row, record if isinstance(record, dict) else {})
        pieces = chunks(research_corpus.transcript(item))
        doc = {
            "schema": TRANSCRIPT_SCHEMA,
            "research_id": rid,
            "created_at": row.created_at.isoformat(),
            "language": row.language,
            "chunks": pieces,
        }
        body = json.dumps(doc, ensure_ascii=False, indent=2).encode()
        files = [
            {**archive.add(f"{base}/transcript.json", body, compress=True), "kind": "transcript_json"},
            {
                **archive.add(f"{base}/transcript.txt", _as_text(pieces).encode(), compress=True),
                "kind": "transcript_text",
            },
        ]
        yield archive.sink.drain()
        for label, data in clips:
            passage = label == "passage"
            path = f"{base}/passage/audio.mp3" if passage else f"{base}/audio/{label}.mp3"
            kind = "passage_audio" if passage else "audio"
            entry = {**archive.add(path, data, compress=False), "kind": kind}
            length = mp3_duration_ms(data)
            if length is None and passage:
                length = await _passage_length(storage, row)
            files.append({**entry, "duration_ms": length})
            yield archive.sink.drain()
        for f in files:
            f.setdefault("duration_ms", None)
        anon = item.record.get("anonymisation") or {} if item.record else {}
        records.append(
            {
                "research_id": rid,
                "created_at": row.created_at.isoformat(),
                "language": row.language,
                "department": (item.record or {}).get("department"),
                "terms_version": (item.record or {}).get("terms_version"),
                "anonymisation": {
                    "version": anon.get("version"),
                    "text_redactions": anon.get("text_redactions"),
                    "voice": anon.get("voice"),
                },
                "files": files,
            }
        )
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generated_at": at.replace(microsecond=0).isoformat(),
        "selection": selection.as_dict(),
        "totals": {
            "records": len(records),
            "audio_files": sum(1 for r in records for f in r["files"] if f["kind"].endswith("audio")),
            "bytes": sum(f["bytes"] for r in records for f in r["files"]),
        },
        "records": records,
        "omitted": omitted,
    }
    archive.add("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode(), compress=True)
    archive.zip.close()
    yield archive.sink.drain()


async def _clip(storage: ObjectStorage, row: ResearchRecord, label: str) -> bytes:
    key = (
        research_corpus.passage_audio_key(row)
        if label == "passage"
        else f"research/{row.research_id}/audio/{label}.mp3"
    )
    if key is None:
        raise KeyError(label)
    return await storage.get(key)
