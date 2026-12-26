"""Mouth envelopes: how open a character's mouth is while a voice clip plays, 50 times a second.

A line with no lip-synced video is said over the character's idle loop, and the booth opens and closes her
mouth with the voice (apps/patient-web/src/lib/mouthEnvelope.ts and stage/MouthLayer.tsx), read on the
voice's own clock (``audio.currentTime``), so it starts, pauses and stops with the sound. This module makes
that envelope from a clip once, when the clip is built, so the pod's browser does not decode every clip
itself (it can: the same rule is implemented there for live speech and for a clip with no envelope).

The rule (keep it identical to ``envelopeOf`` in mouthEnvelope.ts):

1. the clip as mono 16 kHz samples (-1..1);
2. frames of 20 ms (``FPS`` = 50): frame i is samples [i*320, (i+1)*320); its RMS, in dBFS (floor -100);
3. the loud reference: the 95th percentile of the frames above -60 dBFS (none: the clip is silent);
4. level = (dB - bottom) / (top - bottom), clamped to 0..1, with top = that reference and bottom =
   max(top - 30, -55);
5. a mouth closes more slowly than it opens: level_i = max(level_i, 0.6 * level_{i-1});
6. quantised to ``LEVELS`` + 1 steps, one digit per frame.

File (``<clip sha>.json``, beside the clip in the media pack's ``mascot/mouth/``)::

    {"schema": 1, "fps": 50, "duration": 2.48, "audio_sha256": "<the mp3's sha256>", "levels": "0013689974…"}

    python -m onvizit_inference.voice.mouth --clips DIR --out DIR      # every <sha>.mp3 of DIR
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import re
import sys
from array import array
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from onvizit_inference.hashing import sha256_bytes

SCHEMA = 1
RATE = 16000
FPS = 50
HOP = RATE // FPS
LEVELS = 9
GATE_DB = -60.0
RANGE_DB = 30.0
BOTTOM_DB = -55.0
RELEASE = 0.6
_SHA = re.compile(r"^[0-9a-f]{64}$")


def levels(samples: Sequence[float]) -> str:
    """The envelope of mono 16 kHz samples (-1..1): one digit 0..9 per 20 ms frame."""
    n = len(samples) // HOP + (1 if len(samples) % HOP else 0)
    db: list[float] = []
    for i in range(n):
        frame = samples[i * HOP : (i + 1) * HOP]
        rms = math.sqrt(sum(x * x for x in frame) / len(frame)) if len(frame) else 0.0
        db.append(20 * math.log10(max(rms, 1e-5)))
    loud = sorted(d for d in db if d > GATE_DB)
    if not loud:
        return "0" * n
    top = loud[int(0.95 * (len(loud) - 1))]
    bottom = max(top - RANGE_DB, BOTTOM_DB)
    span = max(top - bottom, 1e-6)
    out: list[str] = []
    prev = 0.0
    for d in db:
        v = max(min((d - bottom) / span, 1.0), 0.0)
        v = max(v, RELEASE * prev)
        prev = v
        out.append(str(round(v * LEVELS)))
    return "".join(out)


def from_pcm16(pcm: bytes) -> list[float]:
    """Little-endian signed 16-bit mono samples as floats."""
    a = array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    if sys.byteorder != "little":
        a.byteswap()
    return [x / 32768.0 for x in a]


async def decode(audio: bytes) -> list[float]:
    """Any clip ffmpeg reads, as mono 16 kHz samples."""
    proc = await asyncio.create_subprocess_exec(
        "ffmpeg",
        "-v",
        "error",
        "-i",
        "pipe:0",
        "-ac",
        "1",
        "-ar",
        str(RATE),
        "-f",
        "s16le",
        "pipe:1",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate(audio)
    if proc.returncode != 0:
        raise ValueError(f"ffmpeg could not decode the clip ({err.decode(errors='replace')[:120]})")
    return from_pcm16(out)


def document(samples: Sequence[float], audio_sha256: str) -> dict[str, Any]:
    return {
        "schema": SCHEMA,
        "fps": FPS,
        "duration": round(len(samples) / RATE, 3),
        "audio_sha256": audio_sha256,
        "levels": levels(samples),
    }


async def envelope(audio: bytes) -> dict[str, Any]:
    """The envelope document of one clip (mp3 bytes)."""
    return document(await decode(audio), sha256_bytes(audio))


def current(path: Path, audio_sha256: str) -> bool:
    """An envelope already made from exactly this audio."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(doc, dict) and doc.get("schema") == SCHEMA and doc.get("audio_sha256") == audio_sha256


def write(out: Path, sha: str, doc: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / f"{sha}.json.tmp"
    tmp.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    os.replace(tmp, out / f"{sha}.json")


async def build(clips: Iterable[tuple[str, bytes]], out: Path) -> tuple[int, int]:
    """Writes ``<out>/<sha>.json`` for each (sha, mp3 bytes) whose envelope is missing or was made from other
    audio. Returns (written, already current)."""
    written = kept = 0
    for sha, audio in clips:
        if not _SHA.match(sha):
            continue
        if current(out / f"{sha}.json", sha256_bytes(audio)):
            kept += 1
            continue
        write(out, sha, await envelope(audio))
        written += 1
    return written, kept


def clips_in(folder: Path) -> Iterable[tuple[str, bytes]]:
    for path in sorted(folder.glob("*.mp3")):
        yield path.stem, path.read_bytes()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="onvizit-mouthbuild", description=__doc__.split("\n\n")[0])
    p.add_argument("--clips", type=Path, required=True, help="a folder of <sha>.mp3 clips")
    p.add_argument("--out", type=Path, required=True, help="where the <sha>.json envelopes go")
    args = p.parse_args(argv)
    written, kept = asyncio.run(build(clips_in(args.clips), args.out))
    print(f"mouth envelopes: {written} written, {kept} already current, in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
