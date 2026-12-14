"""Realtime STT relay: booth PCM16 16 kHz mono → ElevenLabs Scribe realtime → partial/final events.

Upstream: ``wss://api.elevenlabs.io/v1/speech-to-text/realtime`` with query ``model_id``,
``language_code=tr``, ``audio_format=pcm_16000``, ``commit_strategy=vad``, ``include_timestamps=true``
and the ``xi-api-key`` header. Audio goes up as ``input_audio_chunk`` messages
(``audio_base_64``, ``commit``, ``sample_rate``); ``partial_transcript`` and
``committed_transcript_with_timestamps`` come back.

Client protocol (api.md): binary frames are audio; text ``{"type": "commit"}`` forces a commit,
``{"type": "end"}`` commits and closes after the last final. Events sent to the client:
``{"type": "partial"|"final", "text", "words": [{"w", "start_ms", "end_ms", "p"?}], "stt_run_id"}`` and
``{"type": "error", "code"}``. ``p`` is the word's probability (``exp(logprob)`` of the provider's
word, 0..1), present only when the provider sends a ``logprob``: the booth checks a medicine name or
a number heard with low confidence. Transcripts are never logged; MEDLOG gets hashes only.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import WebSocketException

from onvizit_inference.egress import EgressPolicy
from onvizit_inference.hashing import sha256_text
from onvizit_inference.ids import uuid7
from onvizit_inference.medlog import MedlogRecord
from onvizit_inference.metrics import Metrics
from onvizit_inference.provider_keys import KeyRef, key_value

SAMPLE_RATE = 16000
BYTES_PER_SECOND = SAMPLE_RATE * 2
MAX_FRAME_BYTES = BYTES_PER_SECOND * 2
UPSTREAM_FAILURES = frozenset(
    {"quota_exceeded", "rate_limited", "resource_exhausted", "session_time_limit_exceeded", "queue_overflow"}
)


def upstream_url(base: str, model_id: str, language: str) -> str:
    query = {
        "model_id": model_id,
        "language_code": language,
        "audio_format": "pcm_16000",
        "commit_strategy": "vad",
        "include_timestamps": "true",
    }
    return f"{base}?{urlencode(query)}"


def words_from(event: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for w in event.get("words") or []:
        if w.get("type", "word") != "word":
            continue
        start, end = w.get("start"), w.get("end")
        word: dict[str, Any] = {
            "w": str(w.get("text", "")),
            "start_ms": int(round(float(start) * 1000)) if start is not None else None,
            "end_ms": int(round(float(end) * 1000)) if end is not None else None,
        }
        p = probability(w.get("logprob"))
        if p is not None:
            word["p"] = p
        out.append(word)
    return out


def probability(logprob: Any) -> float | None:
    """A word's ``logprob`` (-inf..0) as a probability rounded to 3 places, or None."""
    if isinstance(logprob, bool) or not isinstance(logprob, int | float) or math.isnan(logprob):
        return None
    return round(min(1.0, max(0.0, math.exp(min(0.0, float(logprob))))), 3)


@dataclass
class RelayStats:
    audio_hash: Any = field(default_factory=hashlib.sha256)
    audio_bytes: int = 0
    segment_bytes: int = 0
    last_chunk_at: float = 0.0
    finals: list[str] = field(default_factory=list)
    latencies_ms: list[float] = field(default_factory=list)


Connector = Callable[[str, dict[str, str]], Any]


def default_connector(url: str, headers: dict[str, str]) -> Any:
    return ws_connect(url, additional_headers=headers, max_size=2**20, open_timeout=5)


class SttRelay:
    def __init__(
        self,
        *,
        ws_url: str,
        api_key: KeyRef,
        model_id: str,
        language: str,
        policy: EgressPolicy,
        metrics: Metrics,
        record: Callable[[MedlogRecord], Awaitable[Any]],
        connector: Connector = default_connector,
    ) -> None:
        self.ws_url = ws_url
        self._api_key = api_key
        self.model_id = model_id
        self.language = language
        self.policy = policy
        self.metrics = metrics
        self.record = record
        self.connector = connector

    async def serve(self, client: WebSocket, session_id: str, language: str | None = None) -> None:
        await client.accept()
        language = language or self.language
        run_id = uuid7()
        stats = RelayStats()
        started = time.perf_counter()
        url = upstream_url(self.ws_url, self.model_id, language)
        outcome = "ok"
        try:
            self.policy.check_url(url)
            key = key_value(self._api_key)
            if not key:
                raise PermissionError("no_api_key")
            async with self.connector(url, {"xi-api-key": key}) as upstream:
                ended = asyncio.Event()
                up_task = asyncio.create_task(self._client_to_upstream(client, upstream, stats, ended))
                down_task = asyncio.create_task(
                    self._upstream_to_client(client, upstream, stats, run_id, ended)
                )
                done, pending = await asyncio.wait({up_task, down_task}, return_when=asyncio.FIRST_COMPLETED)
                if up_task in done and not up_task.exception() and ended.is_set():
                    # Client asked to end: give upstream a moment to deliver the last final.
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(asyncio.shield(down_task), timeout=3.0)
                for task in pending:
                    task.cancel()
                for task in (up_task, down_task):
                    with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect, WebSocketException):
                        exc = task.exception() if task.done() and not task.cancelled() else None
                        if isinstance(exc, UpstreamError):
                            outcome = "upstream_error"
                            await self._send(
                                client, {"type": "error", "code": exc.code, "stt_run_id": run_id}
                            )
        except (OSError, WebSocketException, PermissionError, TimeoutError) as exc:
            outcome = "connect_failed"
            code = "no_api_key" if isinstance(exc, PermissionError) else "upstream_unavailable"
            await self._send(client, {"type": "error", "code": code, "stt_run_id": run_id})
        finally:
            self.metrics.stt_sessions.labels(outcome=outcome).inc()
            latency = sum(stats.latencies_ms) / len(stats.latencies_ms) if stats.latencies_ms else 0.0
            await self.record(
                MedlogRecord(
                    run_id=run_id,
                    lane="stt",
                    model_id=self.model_id,
                    model_version=f"{self.model_id}:{language}",
                    input_ref=stats.audio_hash.hexdigest(),
                    output_ref=sha256_text("\n".join(stats.finals)),
                    schema_valid=outcome == "ok",
                    latency_ms=int(latency if stats.latencies_ms else (time.perf_counter() - started) * 1000),
                    outcome=outcome,
                    session_id=session_id,
                )
            )
            with contextlib.suppress(RuntimeError, WebSocketDisconnect):
                await client.close()

    @staticmethod
    async def _send(client: WebSocket, payload: dict[str, Any]) -> None:
        with contextlib.suppress(RuntimeError, WebSocketDisconnect):
            await client.send_text(json.dumps(payload, ensure_ascii=False))

    async def _client_to_upstream(
        self, client: WebSocket, upstream: Any, stats: RelayStats, ended: asyncio.Event
    ) -> None:
        while True:
            message = await client.receive()
            if message["type"] == "websocket.disconnect":
                return
            data = message.get("bytes")
            if data is not None:
                if not data or len(data) > MAX_FRAME_BYTES or len(data) % 2:
                    continue
                stats.audio_hash.update(data)
                stats.audio_bytes += len(data)
                stats.segment_bytes += len(data)
                stats.last_chunk_at = time.perf_counter()
                await upstream.send(self._chunk(data, commit=False))
                continue
            try:
                control = json.loads(message.get("text") or "{}")
            except ValueError:
                continue
            kind = control.get("type") if isinstance(control, dict) else None
            if kind in {"commit", "end"}:
                stats.last_chunk_at = time.perf_counter()
                await upstream.send(self._chunk(b"", commit=True))
            if kind == "end":
                ended.set()
                return

    @staticmethod
    def _chunk(data: bytes, *, commit: bool) -> str:
        return json.dumps(
            {
                "message_type": "input_audio_chunk",
                "audio_base_64": base64.b64encode(data).decode("ascii"),
                "commit": commit,
                "sample_rate": SAMPLE_RATE,
            }
        )

    async def _upstream_to_client(
        self, client: WebSocket, upstream: Any, stats: RelayStats, run_id: str, ended: asyncio.Event
    ) -> None:
        async for raw in upstream:
            try:
                event = json.loads(raw)
            except (ValueError, TypeError):
                continue
            kind = event.get("message_type", "")
            if kind == "partial_transcript":
                await self._send(
                    client,
                    {"type": "partial", "text": event.get("text", ""), "words": [], "stt_run_id": run_id},
                )
            elif kind == "committed_transcript_with_timestamps":
                text = str(event.get("text", ""))
                now = time.perf_counter()
                if stats.last_chunk_at:
                    latency_s = max(0.0, now - stats.last_chunk_at)
                    stats.latencies_ms.append(latency_s * 1000)
                    audio_s = stats.segment_bytes / BYTES_PER_SECOND
                    if audio_s > 0:
                        self.metrics.stt_rtf.observe(latency_s / audio_s)
                stats.segment_bytes = 0
                stats.finals.append(text)
                await self._send(
                    client, {"type": "final", "text": text, "words": words_from(event), "stt_run_id": run_id}
                )
                if ended.is_set():
                    return
            elif kind.endswith("error") or kind in UPSTREAM_FAILURES:
                raise UpstreamError(str(event.get("error_type") or kind))


class UpstreamError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code
