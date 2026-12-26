"""``onvizitctl acceptance``'s speech round trip (row ``stt round-trip``): the pod's voice says a fixed
sentence and the pod's speech recogniser hears it back, through the booth exactly as a kiosk uses them.

1. a test patient's visit with voice consent (``voice_recording``), up to the complaint screen;
2. ``POST /api/v1/tts`` with :data:`PHRASE` → its clip (``audio/*``), fetched whole;
3. the clip as 16 kHz mono PCM16: a WAV is read with the standard library; anything else (MP3, Ogg) goes
   through ``ffmpeg`` when the machine has one (``no_decoder:<type>`` otherwise);
4. the booth's speech socket ``/api/v1/sessions/{id}/stt`` gets the samples in 100 ms frames, a second of
   silence and ``end``; the ``final`` transcripts are joined;
5. ``ok`` when at least half the phrase's words come back (case and punctuation aside). Against the
   commissioning stand-in, which does not listen, a non-empty transcript is enough (``stand_in``).

The phrase is a fixed sentence of no one; nothing a patient said is sent, and nothing is printed but the
row's code. The socket client is ``websockets`` from the release's environment (the api's own).
"""

from __future__ import annotations

import array
import asyncio
import contextlib
import io
import json
import re
import shutil
import ssl
import subprocess
import sys
import wave
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

PHRASE = "Üç gündür başım ağrıyor ve biraz ateşim var."
RATE = 16000
FRAME_MS = 100
VOICE_SCOPES = ("health_data_processing", "ai_processing_cross_border", "voice_recording")
MIN_OVERLAP = 0.5
_WORD = re.compile(r"\w+", re.UNICODE)


def words(text: str) -> list[str]:
    """Lower-case words, Turkish dotted and dotless i folded alike."""
    folded = text.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    return _WORD.findall(folded)


def overlap(said: str, heard: str) -> float:
    """The share of the phrase's words found in the transcript."""
    want = words(said)
    got = set(words(heard))
    return sum(w in got for w in want) / len(want) if want else 0.0


def _resample(samples: array.array, rate: int) -> array.array:
    """Linear resampling of 16-bit mono samples to :data:`RATE`."""
    if rate == RATE or not samples:
        return samples
    out = array.array("h")
    step = rate / RATE
    n = int(len(samples) / step)
    for i in range(n):
        x = i * step
        j = int(x)
        frac = x - j
        b = samples[j + 1] if j + 1 < len(samples) else samples[j]
        out.append(int(samples[j] + (b - samples[j]) * frac))
    return out


def wav_pcm16(data: bytes) -> bytes:
    """A 16-bit PCM WAV as 16 kHz mono PCM16; raises ValueError for anything else."""
    try:
        with wave.open(io.BytesIO(data)) as wav:
            channels, width, rate = wav.getnchannels(), wav.getsampwidth(), wav.getframerate()
            frames = wav.readframes(wav.getnframes())
    except (wave.Error, EOFError) as exc:
        raise ValueError("not_wav") from exc
    if width != 2:
        raise ValueError("not_pcm16")
    samples = array.array("h", frames)
    if sys.byteorder == "big":
        samples.byteswap()
    if channels > 1:
        samples = array.array(
            "h", (sum(samples[i : i + channels]) // channels for i in range(0, len(samples), channels))
        )
    out = _resample(samples, rate)
    if sys.byteorder == "big":
        out.byteswap()
    return out.tobytes()


def ffmpeg_pcm16(data: bytes, which: Callable[[str], str | None] = shutil.which) -> bytes | None:
    """Any clip as 16 kHz mono PCM16 through the machine's ffmpeg; None without one or on failure."""
    program = which("ffmpeg")
    if program is None:
        return None
    try:
        done = subprocess.run(  # noqa: S603 - the machine's ffmpeg, fixed arguments
            [program, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "s16le", "-ac", "1",
             "-ar", str(RATE), "pipe:1"],
            input=data, capture_output=True, timeout=60, check=False,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 and done.stdout else None


def to_pcm16(data: bytes, content_type: str) -> bytes | str:
    """The clip as PCM16 at 16 kHz, or the code that says why not."""
    with contextlib.suppress(ValueError):
        return wav_pcm16(data)
    decoded = ffmpeg_pcm16(data)
    return decoded if decoded else f"no_decoder:{content_type.split(';')[0].strip() or 'unknown'}"


def frames(pcm: bytes) -> list[bytes]:
    """100 ms frames of the samples, then a second of silence (the end of an utterance)."""
    size = RATE * FRAME_MS // 1000 * 2
    padded = pcm + b"\x00\x00" * RATE
    return [padded[i : i + size] for i in range(0, len(padded), size)]


async def _listen(url: str, cookie: str, origin: str, pcm: bytes, timeout: float) -> tuple[str, str]:
    """(joined final transcripts, error code or "") of one utterance on the booth's speech socket."""
    try:  # the api's dependency, in the same release environment
        from websockets.asyncio.client import connect
        from websockets.exceptions import ConnectionClosed, InvalidStatus
    except ImportError:
        return "", "no_websockets"

    context = None
    if url.startswith("wss://"):
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE  # the pod's own panel on loopback
    finals: list[str] = []
    try:
        async with asyncio.timeout(timeout):
            async with connect(url, ssl=context, additional_headers={"Cookie": cookie, "Origin": origin},
                               proxy=None, max_size=2**20) as ws:  # fmt: skip
                for frame in frames(pcm):
                    await ws.send(frame)
                await ws.send(json.dumps({"type": "end"}))
                with contextlib.suppress(ConnectionClosed):  # the booth closes after the last final
                    async for message in ws:
                        if isinstance(message, bytes):
                            continue
                        event = json.loads(message)
                        if event.get("type") == "error":
                            return " ".join(finals), str(event.get("code") or "error")
                        if event.get("type") == "final" and isinstance(event.get("text"), str):
                            finals.append(event["text"])
    except InvalidStatus as exc:
        return "", f"socket_http_{exc.response.status_code}"
    except (OSError, TimeoutError) as exc:
        return " ".join(finals), type(exc).__name__.lower()
    return " ".join(finals), ""


def open_voice_session(booth: Any, tc: str) -> tuple[str | None, str]:
    """A visit with voice consent up to the complaint: (session id, "") or (None, where it stopped)."""
    from onvizit_ctl import acceptance

    status, found = booth.call("POST", "/booth/lookup", {"tc": tc})
    if status != 200 or not isinstance(found, dict) or not found.get("appointments"):
        return None, "lookup_failed"
    start = {"lookup_id": found["lookup_id"], "choice_id": found["appointments"][0]["choice_id"],
             "confirmed": True, "on_existing": "restart", "language": "tr", "mode": "voice"}  # fmt: skip
    status, started = booth.call("POST", "/booth/sessions", start)
    if status in (200, 201) and isinstance(started, dict) and started.get("resumed"):
        return None, acceptance.RESUMED_OPEN_VISIT  # never a visit it did not start (12-24 review)
    if status != 201 or not isinstance(started, dict):
        return None, "start_failed"
    sid = str(started["session_id"])
    state = started.get("state") or {}
    for _ in range(6):
        screen = state.get("screen") if isinstance(state, dict) else None
        if screen == "consent":
            body, code = acceptance.consent_body(booth, list(VOICE_SCOPES))
            if body is None:
                return None, code
            status, state = booth.call("POST", f"/sessions/{sid}/consent", body)
        elif isinstance(state, dict) and (state.get("answerer") or {}).get("required"):
            status, state = booth.call(
                "POST", f"/sessions/{sid}/answerer", {"answerer": "parent", "reason": "start"}
            )
        else:
            return sid, ""
        if status not in (200, 201):
            return None, "consent_failed"
    return sid, ""


def round_trip(booth: Any, tc: str, *, stand_in: bool, timeout: float = 60.0) -> str:
    """The row's code: ``ok``, ``stand_in``, or where the round trip stopped."""
    sid, stopped = open_voice_session(booth, tc)
    if sid is None:
        return stopped
    try:
        return _round_trip(booth, sid, stand_in=stand_in, timeout=timeout)
    finally:
        close_session(booth, sid)


def close_session(booth: Any, sid: str) -> None:
    """The check's own visit ends with it (12-24 review: one left open at the complaint sat on the test
    patient's row): its consent is withdrawn, which closes the session. Best effort."""
    try:
        booth.call("POST", f"/sessions/{sid}/consent/withdraw", {"scopes": list(VOICE_SCOPES)})
    except Exception:  # noqa: BLE001, S110 - the row's code is the round trip's, whatever the close says
        pass


def _round_trip(booth: Any, sid: str, *, stand_in: bool, timeout: float) -> str:
    status, said = booth.call("POST", "/tts", {"text_tr": PHRASE, "language": "tr"})
    clip = said.get("clip_url") if status == 200 and isinstance(said, dict) else None
    if not isinstance(clip, str) or not clip:
        return f"tts_{status}"
    status, content_type, data = booth.fetch(clip)
    if status not in (200, 206) or not content_type.startswith("audio/") or not data:
        return f"clip_{status}"
    pcm = to_pcm16(data, content_type)
    if isinstance(pcm, str):
        return pcm
    parts = urlsplit(booth.base)
    scheme = "wss" if parts.scheme == "https" else "ws"
    url = f"{scheme}://{parts.netloc}/api/v1/sessions/{sid}/stt"
    cookie = "; ".join(f"{k}={v}" for k, v in booth.cookies.items())
    heard, error = asyncio.run(_listen(url, cookie, booth.base, pcm, timeout))
    if error:
        return f"stt:{error}"
    if not heard.strip():
        return "no_transcript"
    if stand_in:
        return "stand_in"
    share = overlap(PHRASE, heard)
    return "ok" if share >= MIN_OVERLAP else f"mismatch:{round(share * 100)}%"
