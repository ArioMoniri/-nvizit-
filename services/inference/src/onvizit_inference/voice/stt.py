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
  commits after ``stt.silence_commit_ms`` of silence, on the client's ``commit`` or on ``end``. The
  client gets one ``final`` per utterance (and partials first, when the endpoint sends them). An
  utterance that fails is reported with its closed code and listening goes on.

Barge-in: the booth stops its own playback when the patient starts to speak; nothing here waits for a
line to finish, so a new utterance is taken while an earlier one is still being transcribed.
"""

from __future__ import annotations

import array
import asyncio
import contextlib
import hashlib
import json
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

__all__ = [
    "Connector",
    "SilenceGate",
    "SttRelay",
    "default_connector",
    "probability",
    "upstream_url",
    "words_from",
]

BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_FRAME_BYTES = BYTES_PER_SECOND * 2
WINDOW_MS = 20
WINDOW_BYTES = BYTES_PER_SECOND * WINDOW_MS // 1000
# After "end": how long the last utterance may take to come back before the connection is closed.
DRAIN_TIMEOUT_S = 35.0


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
    """

    def __init__(
        self,
        silence_ms: int,
        *,
        threshold: int = 500,
        lead_in_ms: int = 300,
        max_utterance_ms: int = 30000,
    ) -> None:
        self.silence_ms = silence_ms
        self.threshold = threshold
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

    def _window(self, window: bytes, out: bytearray) -> bool:
        is_loud = loud(window, self.threshold)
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
    ) -> None:
        self.adapter = adapter
        self.model_id = model_id
        self.language = language
        self.metrics = metrics
        self.record = record
        self.silence_commit_ms = silence_commit_ms

    async def serve(self, client: WebSocket, session_id: str, language: str | None = None) -> None:
        await client.accept()
        language = language or self.language
        run_id = uuid7()
        stats = RelayStats()
        started = time.perf_counter()
        outcome = "ok"
        session = self.adapter.session(language=language)
        commits: set[asyncio.Task[None]] = set()

        def commit() -> None:
            task = asyncio.create_task(self._commit(client, session, stats, run_id))
            commits.add(task)
            task.add_done_callback(commits.discard)

        pump = asyncio.create_task(self._events_to_client(client, session, stats, run_id))
        reader = asyncio.create_task(self._client_to_session(client, session, commit, stats))
        tasks = (reader, pump)
        try:
            await asyncio.wait({reader, pump}, return_when=asyncio.FIRST_COMPLETED)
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
        finally:
            for task in (*tasks, *commits):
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
        self, client: WebSocket, session: SttSession, commit: Callable[[], None], stats: RelayStats
    ) -> bool:
        """Returns True when the client sent ``end``, False when it went away."""
        streaming = self.adapter.streaming
        gate = None if streaming else SilenceGate(self.silence_commit_ms)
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
                if gate is None:
                    stats.segment_bytes += len(data)
                    stats.last_chunk_at = time.perf_counter()
                    await session.send(data)
                    continue
                more: bytes | None = data
                while more is not None:
                    heard, ended = gate.feed(more)
                    if heard:
                        stats.segment_bytes += len(heard)
                        stats.last_chunk_at = time.perf_counter()
                        await session.send(heard)
                    if ended:
                        commit()
                        # The adapter takes its samples before its first await: one turn of the loop
                        # lets it, before the next utterance adds to them.
                        await asyncio.sleep(0)
                    more = b"" if ended and gate.backlog else None
                continue
            try:
                control = json.loads(message.get("text") or "{}")
            except ValueError:
                continue
            kind = control.get("type") if isinstance(control, dict) else None
            if kind in {"commit", "end"}:
                stats.last_chunk_at = time.perf_counter()
                if gate is None:
                    await session.commit()
                else:
                    if tail := gate.flush():
                        stats.segment_bytes += len(tail)
                        await session.send(tail)
                    commit()
                    await asyncio.sleep(0)
            if kind == "end":
                return True

    async def _commit(self, client: WebSocket, session: SttSession, stats: RelayStats, run_id: str) -> None:
        """One utterance of a non-streaming adapter, off the reading task: a request that takes seconds
        must not stop the microphone. Its failure is that utterance's alone."""
        try:
            await session.commit()
        except AdapterError as exc:
            stats.failed_utterances += 1
            stats.last_failure = exc.code
            stats.segment_bytes = 0
            await self._send(client, {"type": "error", "code": exc.code, "stt_run_id": run_id})

    async def _events_to_client(
        self, client: WebSocket, session: SttSession, stats: RelayStats, run_id: str
    ) -> None:
        async for event in session.events():
            if event.type == "final":
                self._observe_final(event, stats)
            await self._send(
                client,
                {"type": event.type, "text": event.text, "words": list(event.words), "stt_run_id": run_id},
            )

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
