"""STT relay: booth PCM16 16 kHz mono → a speech-to-text adapter → partial/final events.

Client protocol (api.md), the same whatever adapter is behind it: binary frames are audio; text
``{"type": "commit"}`` forces a commit, ``{"type": "end"}`` commits and closes after the last final.
Events sent to the client: ``{"type": "partial"|"final", "text", "words": [{"w", "start_ms", "end_ms",
"p"?}], "stt_run_id"}`` and ``{"type": "error", "code"}``. ``p`` is the word's probability (0..1), present
only when the endpoint reports one: the booth checks a medicine name or a number heard with low
confidence. Transcripts are never logged; MEDLOG gets hashes only.

Two kinds of adapter (``SttAdapter.streaming``, see ``voice/adapters/base.py``):

- streaming (ElevenLabs realtime): every frame goes up as it arrives and the endpoint finds the pauses.
- not streaming (``http``, ``fake``): the relay keeps the microphone open without a talk button. An
  energy gate (:class:`SilenceGate`) drops the quiet room, hands the adapter one utterance at a time and
  commits after ``stt.silence_commit_ms`` of silence, on the client's ``commit`` or on ``end``. Its level
  follows the room (``stt.gate_margin_db`` over the noise floor, between ``GATE_FLOOR_DBFS`` and
  ``GATE_CEILING_DBFS``): a fixed level of about -36 dBFS let a quiet patient through to no one (the pod,
  24 Dec: the booth showed it heard, the endpoint got nothing, no error anywhere). The
  client gets one ``final`` per utterance (and partials first, when the endpoint sends them). An
  utterance that fails is reported with its closed code and listening goes on.

Barge-in: the booth stops its own playback when the patient starts to speak; nothing here waits for a
line to finish, so a new utterance is taken while an earlier one is still being transcribed.

Hearing (``voice/hearing.py``): a client that sends ``{"type": "hearing", "on": true}`` also gets, right
after each utterance's ``final``, ``{"type": "hearing", ...}`` with that utterance's level, noise floor,
SNR, clipping, speech ratio and the endpoint's confidence, and the verdict on them (``quality``,
``distance``, ``reason``) under the ``hearing.*`` thresholds. Numbers and words only, never logged with
anything that names the patient. A client that does not ask gets the protocol above unchanged.

Sneezes (``voice/sneeze.py``, v1.0.1): a client that sends ``{"type": "sounds", "on": true}`` (the booth, when
``voice.bless_sneeze`` is on) has each utterance of a non-streaming adapter looked at as well. Every utterance
is posted to the endpoint as before, and its ``final`` sent as before: no audio is ever dropped, so no word is
ever lost to the detector. When the detector took the utterance for a sneeze and the endpoint heard no words
in it (an empty ``final``), the client also gets ``{"type": "sound", "kind": "sneeze", "stt_run_id"}`` after
that final, and no hearing event for it. Any words make it an ordinary final, with no sound event. Counted in
``onvizit_inference_stt_sneezes_total``. A client that does not ask gets the protocol above unchanged.

Interim transcripts (``hearing.interim_ms``, off at 0): a request/response endpoint gives no partials while
the patient speaks. With the setting on, every ``interim_ms`` of an utterance in progress its audio so far
is posted as a separate request, and the answer is sent as a ``partial`` (replaced by the utterance's
``final``); it never holds up a final (it does not wait in the utterance queue), and at most one is in
flight. Measured with a stub in docs/speech-adapters.md ("Interim transcripts").
"""

from __future__ import annotations

import array
import asyncio
import contextlib
import hashlib
import json
import logging
import math
import sys
import time
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from starlette.websockets import WebSocket, WebSocketDisconnect

from onvizit_inference.hashing import sha256_text
from onvizit_inference.ids import uuid7
from onvizit_inference.medlog import MedlogRecord
from onvizit_inference.metrics import Metrics
from onvizit_inference.voice.adapters.base import SAMPLE_RATE, AdapterError, SttAdapter, SttEvent, SttSession
from onvizit_inference.voice.adapters.elevenlabs import (
    Connector,
    default_connector,
    probability,
    upstream_url,
    words_from,
)
from onvizit_inference.voice.hearing import (
    HearingMeter,
    HearingThresholds,
    UtteranceQuality,
    assess,
    confidence_of,
)
from onvizit_inference.voice.hearing import event as hearing_event
from onvizit_inference.voice.sneeze import SneezeDetector

__all__ = [
    "Connector",
    "SilenceGate",
    "SttRelay",
    "default_connector",
    "probability",
    "upstream_url",
    "words_from",
]

logger = logging.getLogger(__name__)

BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_FRAME_BYTES = BYTES_PER_SECOND * 2
WINDOW_MS = 20
WINDOW_BYTES = BYTES_PER_SECOND * WINDOW_MS // 1000
# After "end": how long the last utterance may take to come back before the connection is closed.
DRAIN_TIMEOUT_S = 35.0
#: The gate's level, adaptive (mic fix, pod 24 Dec): ``stt.gate_margin_db`` over the room's noise floor, never
#: under the floor (a silent room does not make a breath speech) nor over the ceiling (the old fixed level, an
#: RMS of 500: a loud room is no worse than before). The client's voice detector and the hearing meter use the
#: same -60 dBFS floor and a 9 dB margin, so what the booth shows as heard is what the endpoint gets.
GATE_FLOOR_DBFS = -60.0
GATE_CEILING_DBFS = 20 * math.log10(500 / 32768)
GATE_MARGIN_DB = 9.0
#: The noise floor: the quietest 20 ms window of the last ``NOISE_WINDOWS`` (3 s). A room's noise is there
#: from the first window; speech has gaps between its syllables, so a speaking patient is not the room.
NOISE_START_DBFS = -65.0
NOISE_WINDOWS = 150
#: A window this far over the noise floor but under the gate's level is a voice the gate did not take: its
#: audio is counted as dropped (``onvizit_inference_stt_gate_dropped_seconds_total``), and a stretch of at
#: least ``MISSED_MS`` of it, ended by a pause, is an utterance missed (counted; a hearing client is told).
NEAR_DB = 3.0
MISSED_MS = 300


def level_dbfs(window: bytes) -> float:
    """Root-mean-square level of 16-bit little-endian samples in dBFS (-100 for digital silence)."""
    samples = array.array("h")
    samples.frombytes(window)
    if sys.byteorder == "big":
        samples.byteswap()
    if not samples:
        return -100.0
    power = sum(s * s for s in samples) / len(samples)
    return max(-100.0, 10 * math.log10(power / (32768 * 32768))) if power > 0 else -100.0


def loud(window: bytes, threshold: int) -> bool:
    """Root-mean-square level of 16-bit little-endian samples against ``threshold``."""
    samples = array.array("h")
    samples.frombytes(window)
    if sys.byteorder == "big":
        samples.byteswap()
    return sum(s * s for s in samples) > threshold * threshold * len(samples)


class SilenceGate:
    """Energy gate over 20 ms windows. ``feed`` returns the samples to hand to the adapter and whether
    the utterance ended. Counted in audio time, not wall-clock time, so a slow network changes nothing.

    Quiet audio before speech is dropped, except the last ``lead_in_ms`` (word onsets are soft). Speech
    starts at the second loud window in a row: one click is not speech. It ends after ``silence_ms`` of
    quiet, or at ``max_utterance_ms`` without a pause.

    With ``margin_db`` (the relay's way) a window is loud over the room's noise floor plus the margin, kept
    between ``GATE_FLOOR_DBFS`` and ``GATE_CEILING_DBFS``; without it, over the fixed RMS ``threshold``.
    ``dropped_ms`` counts audio of a voice under the level; ``missed`` the stretches of it ended by a pause.
    """

    def __init__(
        self,
        silence_ms: int,
        *,
        threshold: int = 500,
        lead_in_ms: int = 300,
        max_utterance_ms: int = 30000,
        margin_db: float | None = None,
    ) -> None:
        self.silence_ms = silence_ms
        self.threshold = threshold
        self.margin_db = margin_db
        self.noise_dbfs = NOISE_START_DBFS
        self._levels: deque[float] = deque(maxlen=NOISE_WINDOWS)
        self.dropped_ms = 0
        self.missed = 0
        self._near_ms = 0
        self._near_quiet_ms = 0
        self.max_utterance_ms = max_utterance_ms
        self.in_speech = False
        self._lead_in: deque[bytes] = deque(maxlen=max(1, lead_in_ms // WINDOW_MS))
        self._onset: bytes | None = None  # one loud window, not yet confirmed by a second
        self._carry = b""
        self._quiet_ms = 0
        self._utterance_ms = 0

    @property
    def backlog(self) -> bool:
        """A whole window is waiting (the utterance ended in the middle of a frame)."""
        return len(self._carry) >= WINDOW_BYTES

    def feed(self, pcm16: bytes) -> tuple[bytes, bool]:
        data = self._carry + pcm16
        out = bytearray()
        offset = 0
        while len(data) - offset >= WINDOW_BYTES:
            window = data[offset : offset + WINDOW_BYTES]
            offset += WINDOW_BYTES
            if self._window(window, out):
                self._carry = data[offset:]
                return bytes(out), True
        self._carry = data[offset:]
        return bytes(out), False

    @property
    def level_dbfs(self) -> float:
        """The gate's level now (dBFS)."""
        if self.margin_db is None:
            return 20 * math.log10(max(1, self.threshold) / 32768)
        return min(GATE_CEILING_DBFS, max(GATE_FLOOR_DBFS, self.noise_dbfs + self.margin_db))

    def _loud(self, window: bytes) -> bool:
        if self.margin_db is None:
            return loud(window, self.threshold)
        db = level_dbfs(window)
        self._levels.append(db)
        self.noise_dbfs = min(self._levels)
        is_loud = db > self.level_dbfs
        if not self.in_speech:
            near = not is_loud and db > max(GATE_FLOOR_DBFS, self.noise_dbfs + NEAR_DB)
            if near:
                self.dropped_ms += WINDOW_MS
                self._near_ms += WINDOW_MS
                self._near_quiet_ms = 0
            elif not is_loud and self._near_ms:
                self._near_quiet_ms += WINDOW_MS
                if self._near_quiet_ms >= self.silence_ms:
                    if self._near_ms >= MISSED_MS:
                        self.missed += 1
                    self._near_ms = self._near_quiet_ms = 0
        if is_loud:
            self._near_ms = self._near_quiet_ms = 0
        return is_loud

    def _window(self, window: bytes, out: bytearray) -> bool:
        is_loud = self._loud(window)
        if not self.in_speech:
            if is_loud and self._onset is not None:
                out += b"".join(self._lead_in) + self._onset + window
                self._lead_in.clear()
                self._onset = None
                self.in_speech = True
                self._quiet_ms = 0
                self._utterance_ms = 2 * WINDOW_MS
            elif is_loud:
                self._onset = window
            else:
                if self._onset is not None:
                    self._lead_in.append(self._onset)
                    self._onset = None
                self._lead_in.append(window)
            return False
        out += window
        self._utterance_ms += WINDOW_MS
        self._quiet_ms = 0 if is_loud else self._quiet_ms + WINDOW_MS
        if self._quiet_ms >= self.silence_ms or self._utterance_ms >= self.max_utterance_ms:
            self.in_speech = False
            return True
        return False

    def flush(self) -> bytes:
        """The client committed: the part-window still held belongs to the utterance, if one is open."""
        tail = self._carry if self.in_speech else b""
        self._carry = b""
        self._lead_in.clear()
        self._onset = None
        self.in_speech = False
        return tail


@dataclass
class RelayStats:
    audio_hash: Any = field(default_factory=hashlib.sha256)
    audio_bytes: int = 0
    segment_bytes: int = 0
    last_chunk_at: float = 0.0
    finals: list[str] = field(default_factory=list)
    latencies_ms: list[float] = field(default_factory=list)
    failed_utterances: int = 0
    last_failure: str = ""
    #: Bytes handed to the adapter since the last commit (0: a commit has nothing to post).
    utterance_bytes: int = 0
    #: ``utterance_bytes`` when the last interim request was made.
    interim_at: int = 0
    commits: int = 0


@dataclass
class HearingState:
    """One connection's hearing service: off until the client asks (``{"type": "hearing", "on": true}``)."""

    on: bool = False
    meter: HearingMeter = field(default_factory=HearingMeter)
    #: Utterance numbers committed and waiting for their final, with their numbers (None: no speech in it).
    pending: dict[int, UtteranceQuality | None] = field(default_factory=dict)
    failed: set[int] = field(default_factory=set)
    interim: asyncio.Task[None] | None = None
    #: Finals given a hearing event (the utterance number of a streaming adapter, which has no commits).
    heard: int = 0
    #: ``{"type": "sounds", "on": true}``: a sneeze the endpoint heard no words in is told
    #: (``voice/sneeze.py``).
    sounds: bool = False
    sneeze: SneezeDetector = field(default_factory=SneezeDetector)
    #: Every committed utterance with samples, waiting for its final: whether the detector took it for a
    #: sneeze. A failed request's entry is removed, so the oldest entry is the one the next final belongs to.
    suspects: dict[int, bool] = field(default_factory=dict)

    def next_pending(self) -> tuple[int, UtteranceQuality | None] | None:
        """The oldest committed utterance whose request did not fail: the one a ``final`` belongs to."""
        for index in sorted(self.pending):
            quality = self.pending.pop(index)
            if index in self.failed:
                self.failed.discard(index)
                continue
            return index, quality
        return None


class SttRelay:
    def __init__(
        self,
        *,
        adapter: SttAdapter,
        model_id: str,
        language: str,
        metrics: Metrics,
        record: Callable[[MedlogRecord], Awaitable[Any]],
        silence_commit_ms: int = 700,
        hearing: HearingThresholds | None = None,
        interim_ms: int = 0,
        gate_margin_db: float = GATE_MARGIN_DB,
    ) -> None:
        self.adapter = adapter
        self.model_id = model_id
        self.language = language
        self.metrics = metrics
        self.record = record
        self.silence_commit_ms = silence_commit_ms
        #: The ``hearing.*`` thresholds; replaced whole from the admin panel (``runtime_settings``).
        self.hearing = hearing or HearingThresholds()
        self.interim_ms = interim_ms
        #: ``stt.gate_margin_db``: how far over the room's noise floor the gate opens (live).
        self.gate_margin_db = gate_margin_db

    async def serve(self, client: WebSocket, session_id: str, language: str | None = None) -> None:
        await client.accept()
        language = language or self.language
        run_id = uuid7()
        stats = RelayStats()
        started = time.perf_counter()
        outcome = "ok"
        session = self.adapter.session(language=language)
        commits: set[asyncio.Task[None]] = set()
        hearing = HearingState()

        def commit() -> None:
            index = stats.commits
            stats.commits += 1
            if hearing.on and stats.utterance_bytes:
                hearing.pending[index] = hearing.meter.take()
            if stats.utterance_bytes:
                hearing.suspects[index] = hearing.sounds and hearing.sneeze.verdict().sneeze
            hearing.sneeze.reset()
            stats.utterance_bytes = stats.interim_at = 0
            task = asyncio.create_task(self._commit(client, session, stats, run_id, hearing, index))
            commits.add(task)
            task.add_done_callback(commits.discard)

        def interim() -> None:
            ask = getattr(session, "interim", None)
            if ask is None or (hearing.interim is not None and not hearing.interim.done()):
                return
            stats.interim_at = stats.utterance_bytes
            hearing.interim = asyncio.create_task(self._interim(client, ask, stats, run_id, stats.commits))

        pump = asyncio.create_task(self._events_to_client(client, session, stats, run_id, hearing))
        reader = asyncio.create_task(
            self._client_to_session(client, session, commit, stats, hearing, interim, run_id)
        )
        tasks = (reader, pump)
        try:
            await asyncio.wait({reader, pump}, return_when=asyncio.FIRST_COMPLETED)
            if hearing.interim is not None:
                hearing.interim.cancel()
            if reader.done() and not reader.cancelled() and not reader.exception() and reader.result():
                # The client asked to end: commits already made deliver their finals, then we close.
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(DRAIN_TIMEOUT_S):
                        if commits:
                            await asyncio.wait(set(commits))
                        if not pump.done():
                            await session.close()
                            await asyncio.wait({pump})
            for task in (*tasks, *commits):
                task.cancel()
            await asyncio.gather(*tasks, *commits, return_exceptions=True)
            for task in tasks:
                exc = None if task.cancelled() else task.exception()
                if isinstance(exc, AdapterError):
                    outcome = "connect_failed" if exc.code == "unreachable" else "upstream_error"
                    await self._send(
                        client, {"type": "error", "code": exc.detail or exc.code, "stt_run_id": run_id}
                    )
                    break
                if exc is not None:
                    # Mic fix (pod, 24 Dec): any other failure of the reader or the pump used to end the
                    # socket as "ok", with no line anywhere. It is logged by its type only (no audio, no
                    # words), counted, and recorded as an error; the socket still closes, and the booth dials
                    # a fresh one.
                    name = "reader" if task is reader else "pump"
                    outcome = "error"
                    self.metrics.stt_relay_errors.labels(stage=name).inc()
                    logger.warning("stt_relay_task_failed stage=%s error=%s", name, type(exc).__name__)
                    break
        finally:
            for task in (*tasks, *commits, *([hearing.interim] if hearing.interim else [])):
                task.cancel()
            if outcome == "ok" and stats.failed_utterances and not stats.finals:
                # Every utterance of a buffered session failed: the provider was down for this patient
                # (issue 15: the pod's STT burn is read from these records).
                outcome = "connect_failed" if stats.last_failure == "unreachable" else "upstream_error"
            self.metrics.stt_sessions.labels(outcome=outcome).inc()
            latency = sum(stats.latencies_ms) / len(stats.latencies_ms) if stats.latencies_ms else 0.0
            # The record is written before the upstream is closed, and shielded: when the client has
            # gone the handler is cancelled, and a slow upstream close must not cost the record.
            record = asyncio.ensure_future(
                self.record(
                    MedlogRecord(
                        run_id=run_id,
                        lane="stt",
                        model_id=self.model_id,
                        model_version=f"{self.model_id}:{language}",
                        input_ref=stats.audio_hash.hexdigest(),
                        output_ref=sha256_text("\n".join(stats.finals)),
                        schema_valid=outcome == "ok",
                        latency_ms=int(
                            latency if stats.latencies_ms else (time.perf_counter() - started) * 1000
                        ),
                        outcome=outcome,
                        session_id=session_id,
                    )
                )
            )
            try:
                await asyncio.shield(record)
            finally:
                with contextlib.suppress(Exception):
                    await session.close()
                with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                    await client.close()

    @staticmethod
    async def _send(client: WebSocket, payload: dict[str, Any]) -> None:
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await client.send_text(json.dumps(payload, ensure_ascii=False))

    async def _client_to_session(
        self,
        client: WebSocket,
        session: SttSession,
        commit: Callable[[], None],
        stats: RelayStats,
        hearing: HearingState | None = None,
        interim: Callable[[], None] | None = None,
        run_id: str = "",
    ) -> bool:
        """Returns True when the client sent ``end``, False when it went away."""
        hearing = hearing or HearingState()
        streaming = self.adapter.streaming
        gate = None if streaming else SilenceGate(self.silence_commit_ms, margin_db=self.gate_margin_db)
        dropped_ms = missed = 0
        while True:
            message = await client.receive()
            if message["type"] == "websocket.disconnect":
                return False
            data = message.get("bytes")
            if data is not None:
                if not data or len(data) > MAX_FRAME_BYTES or len(data) % 2:
                    continue
                stats.audio_hash.update(data)
                stats.audio_bytes += len(data)
                if hearing.on:
                    hearing.meter.feed(data)
                if gate is None:
                    stats.segment_bytes += len(data)
                    stats.utterance_bytes += len(data)
                    stats.last_chunk_at = time.perf_counter()
                    await session.send(data)
                    continue
                more: bytes | None = data
                while more is not None:
                    opening = not gate.in_speech
                    room = gate.noise_dbfs
                    heard, ended = gate.feed(more)
                    if heard and hearing.sounds:
                        if opening:
                            hearing.sneeze.reset(room)
                        hearing.sneeze.feed(heard)
                    if heard:
                        stats.segment_bytes += len(heard)
                        stats.utterance_bytes += len(heard)
                        stats.last_chunk_at = time.perf_counter()
                        await session.send(heard)
                        step = self.interim_ms * BYTES_PER_SECOND // 1000
                        grown = stats.utterance_bytes - stats.interim_at
                        if interim and step and not ended and grown >= step:
                            interim()
                    if ended:
                        commit()
                        # The adapter takes its samples before its first await: one turn of the loop
                        # lets it, before the next utterance adds to them.
                        await asyncio.sleep(0)
                    more = b"" if ended and gate.backlog else None
                if gate.dropped_ms > dropped_ms:
                    self.metrics.stt_gate_dropped.inc((gate.dropped_ms - dropped_ms) / 1000)
                    dropped_ms = gate.dropped_ms
                if gate.missed > missed:
                    missed = gate.missed
                    self.metrics.stt_gate_missed.inc()
                    await self._missed(client, hearing, run_id)
                continue
            try:
                control = json.loads(message.get("text") or "{}")
            except ValueError:
                continue
            kind = control.get("type") if isinstance(control, dict) else None
            if kind == "hearing":
                hearing.on = control.get("on") is True
                continue
            if kind == "sounds":
                hearing.sounds = control.get("on") is True and not self.adapter.streaming
                continue
            if kind in {"commit", "end"}:
                stats.last_chunk_at = time.perf_counter()
                if gate is None:
                    await session.commit()
                else:
                    if tail := gate.flush():
                        stats.segment_bytes += len(tail)
                        stats.utterance_bytes += len(tail)
                        await session.send(tail)
                        if hearing.sounds:
                            hearing.sneeze.feed(tail)
                    commit()
                    await asyncio.sleep(0)
            if kind == "end":
                return True

    async def _missed(self, client: WebSocket, hearing: HearingState, run_id: str) -> None:
        """A voice the gate did not take, ended by a pause: nothing goes to the endpoint, but a client that
        asked for hearing is told how it was heard (``utterance`` -1: not an utterance that was transcribed),
        so the booth can say it did not hear rather than wait in silence."""
        if not hearing.on:
            return
        quality = hearing.meter.take()
        if quality is None:
            return
        verdict = assess(quality, self.hearing)
        self.metrics.stt_hearing.labels(result=verdict.quality, reason=verdict.reason).inc()
        await self._send(client, hearing_event(quality, verdict, run_id, -1))

    async def _commit(
        self,
        client: WebSocket,
        session: SttSession,
        stats: RelayStats,
        run_id: str,
        hearing: HearingState | None = None,
        index: int = 0,
    ) -> None:
        """One utterance of a non-streaming adapter, off the reading task: a request that takes seconds
        must not stop the microphone. Its failure is that utterance's alone."""
        try:
            await session.commit()
        except AdapterError as exc:
            if hearing is not None and index in hearing.pending:
                hearing.failed.add(index)
            if hearing is not None:
                hearing.suspects.pop(index, None)
            stats.failed_utterances += 1
            stats.last_failure = exc.code
            stats.segment_bytes = 0
            await self._send(client, {"type": "error", "code": exc.code, "stt_run_id": run_id})

    async def _interim(
        self,
        client: WebSocket,
        ask: Callable[[], Awaitable[SttEvent | None]],
        stats: RelayStats,
        run_id: str,
        commits: int,
    ) -> None:
        """An interim transcript of the utterance in progress, sent as a ``partial`` only while that
        utterance is still open (its final replaces it). A failure is dropped: the final still comes."""
        with contextlib.suppress(AdapterError):
            event = await ask()
            if event is not None and event.text and stats.commits == commits:
                await self._send(
                    client, {"type": "partial", "text": event.text, "words": [], "stt_run_id": run_id}
                )

    async def _events_to_client(
        self,
        client: WebSocket,
        session: SttSession,
        stats: RelayStats,
        run_id: str,
        hearing: HearingState | None = None,
    ) -> None:
        async for event in session.events():
            sneeze = False
            if event.type == "final":
                self._observe_final(event, stats)
                if hearing is not None and hearing.suspects and not self.adapter.streaming:
                    sneeze = hearing.suspects.pop(min(hearing.suspects)) and not event.text.strip()
            await self._send(
                client,
                {"type": event.type, "text": event.text, "words": list(event.words), "stt_run_id": run_id},
            )
            if sneeze and hearing is not None:
                # Only a sneeze, and the endpoint heard no words in it: never an answer, never a hearing line.
                if hearing.on:
                    hearing.next_pending()
                self.metrics.stt_sneezes.inc()
                await self._send(client, {"type": "sound", "kind": "sneeze", "stt_run_id": run_id})
                continue
            if event.type == "final" and hearing is not None and hearing.on:
                await self._send_hearing(client, event, hearing, run_id)

    async def _send_hearing(
        self, client: WebSocket, event: SttEvent, hearing: HearingState, run_id: str
    ) -> None:
        if self.adapter.streaming:
            index, quality = hearing.heard, hearing.meter.take()
        else:
            found = hearing.next_pending()
            if found is None:
                return
            index, quality = found
        if quality is None:
            return
        quality = quality.with_confidence(confidence_of(event.words, event.confidence))
        hearing.heard += 1
        verdict = assess(quality, self.hearing)
        self.metrics.stt_hearing.labels(result=verdict.quality, reason=verdict.reason).inc()
        await self._send(client, hearing_event(quality, verdict, run_id, index))

    def _observe_final(self, event: SttEvent, stats: RelayStats) -> None:
        now = time.perf_counter()
        if stats.last_chunk_at:
            latency_s = max(0.0, now - stats.last_chunk_at)
            stats.latencies_ms.append(latency_s * 1000)
            audio_s = stats.segment_bytes / BYTES_PER_SECOND
            if audio_s > 0:
                self.metrics.stt_rtf.observe(latency_s / audio_s)
        stats.segment_bytes = 0
        stats.finals.append(event.text)
