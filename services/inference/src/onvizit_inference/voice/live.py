"""Live speech: lines that have no pre-rendered clip (model-phrased follow-up questions, the patient
story) are synthesised on request and kept for that visit only.

- The text goes through the same spoken-form rule as every clip (digits written out, P12) before any
  adapter sees it; text that still holds a digit is refused and nothing is sent.
- Synthesis has a deadline (``tts.live_deadline_ms``). When it is missed, when no endpoint is set or when
  the endpoint fails, the caller gets one closed code and shows the line as text.
- The audio is held in memory, under the visit and the line id. Nothing is written to disk. It is
  removed when the visit closes (:meth:`LiveSpeech.close_visit`); a visit that is never closed is swept
  after ``live_speech_ttl_s``; a restart forgets everything.
- Barge-in: :meth:`LiveSpeech.cancel` stops a synthesis in flight and drops a ready line. The booth stops
  its own playback; an interrupted line is not synthesised again unless it is asked for again.
- Audio is produced at natural speed. Speaking rate is a playback property and is never sent.

Log lines carry a closed code, a duration and a size: never the text, the visit or the line id.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from onvizit_protocols.voices import VoiceSexError

from onvizit_inference.voice.adapters.base import ADAPTER_ERROR_CODES, AdapterError, TtsAdapter, TtsAudio
from onvizit_inference.voice.adapters.elevenlabs import TtsError
from onvizit_inference.voice.vida import VidaVoice

log = logging.getLogger("onvizit.inference.live_speech")

LIVE_CODES = ADAPTER_ERROR_CODES | {
    "not_configured",
    "deadline",
    "cancelled",
    "numeral_after_normalisation",
    "too_many_lines",
    "too_large",
    "invalid_line",
}
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
MAX_LINE_BYTES = 8 * 1024 * 1024

# (text, language) → the spoken form; raises :class:`TtsError` (``ClipService.spoken_text``).
SpokenText = Callable[[str, str], str]


class LiveSpeechError(Exception):
    """``code`` is one of :data:`LIVE_CODES`; nothing else is carried."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LiveLine:
    mime: str
    size: int


@dataclass
class _Visit:
    opened_at: float
    lines: dict[str, TtsAudio] = field(default_factory=dict)
    in_flight: dict[str, asyncio.Task[TtsAudio]] = field(default_factory=dict)


class LiveSpeech:
    def __init__(
        self,
        adapter: TtsAdapter | None,
        spoken_text: SpokenText,
        *,
        voice: str,
        fmt: str,
        deadline_ms: int,
        max_lines_per_visit: int = 64,
        choose: Callable[[TtsAdapter, str], str] | None = None,
        languages: tuple[str, ...] = ("tr",),
    ) -> None:
        self.adapter = adapter
        self._spoken_text = spoken_text
        self.voice = voice
        #: The voice of the character who speaks live lines, by the character's sex (owner decision 164,
        #: voice/characters.py): given the adapter and ``voice`` (``tts.voice``), the voice to ask for; raises
        #: ``VoiceSexError`` for a voice of the other sex, and the line is then shown as text.
        self.choose = choose
        #: Owner decision 183: Viva's female on-prem voice for her live lines on the pod ("" : none).
        self.viva_voice = ""
        #: ``tts.voices``: the voice per line language (``{"ar": "..."}``); a language not listed is spoken
        #: with ``voice``. ``languages`` are the booth's languages, for the probe's voice notes.
        self.voices: dict[str, str] = {}
        self.languages = languages
        self.fmt = fmt
        self.deadline_ms = deadline_ms
        self.max_lines_per_visit = max_lines_per_visit
        self._visits: dict[str, _Visit] = {}
        #: Owner decision 202: Vida's own male voice of this speech service (``voices.vida.on_prem_voice``).
        self.vida = VidaVoice()

    @property
    def configured(self) -> bool:
        return self.adapter is not None and getattr(self.adapter, "configured", True)

    @property
    def stored_bytes(self) -> int:
        return sum(len(audio.data) for visit in self._visits.values() for audio in visit.lines.values())

    def voice_for(self, language: str) -> str:
        """The voice a line in ``language`` is spoken with."""
        return self.voices.get(language) or self.voice

    def voice_notes(self) -> list[str]:
        """Health notes: each booth language with no voice of its own in ``tts.voices`` while voices are
        set per language (that language is then spoken with ``tts.voice``, which may not speak it)."""
        if not self.voices:
            return [] if self.languages == ("tr",) else ["tts.voices is empty: every language uses tts.voice"]
        return [
            f"{lang}: no voice in tts.voices; spoken with tts.voice"
            for lang in self.languages
            if not self.voices.get(lang)
        ]

    def get(self, visit_id: str, line_id: str) -> TtsAudio | None:
        visit = self._visits.get(visit_id)
        return visit.lines.get(line_id) if visit else None

    async def prepare(self, visit_id: str, line_id: str, text: str, language: str = "tr") -> LiveLine:
        """Synthesise the line for this visit, or return the one already held. Raises
        :class:`LiveSpeechError`; the caller then shows the line as text."""
        started = time.perf_counter()
        try:
            audio = await self._prepare(visit_id, line_id, text, language)
        except LiveSpeechError as exc:
            self._log(exc.code, started, 0)
            raise
        self._log("ok", started, len(audio.data))
        return LiveLine(mime=audio.mime, size=len(audio.data))

    async def _prepare(self, visit_id: str, line_id: str, text: str, language: str) -> TtsAudio:
        if not _ID.fullmatch(visit_id) or not _ID.fullmatch(line_id):
            raise LiveSpeechError("invalid_line")
        adapter = self.adapter
        if adapter is None or not self.configured:
            raise LiveSpeechError("not_configured")
        try:
            spoken = self._spoken_text(text, language)
        except TtsError as exc:
            known = exc.code in {"numeral_after_normalisation", "language_unavailable"}
            raise LiveSpeechError(exc.code if known else "bad_response") from None
        visit = self._visits.setdefault(visit_id, _Visit(opened_at=time.monotonic()))
        if (held := visit.lines.get(line_id)) is not None:
            return held
        if len(visit.lines) + len(visit.in_flight) >= self.max_lines_per_visit:
            raise LiveSpeechError("too_many_lines")
        try:
            voice = (
                self.choose(adapter, self.voice_for(language))
                if self.choose is not None
                else self.voice_for(language)
            )
        except VoiceSexError as exc:
            log.warning("live speech refused: %s", exc.check.message)
            raise LiveSpeechError("not_configured") from None
        task = asyncio.ensure_future(adapter.synthesize(spoken, language=language, voice=voice, fmt=self.fmt))
        visit.in_flight[line_id] = task
        try:
            async with asyncio.timeout(self.deadline_ms / 1000):
                audio = await asyncio.shield(task)
        except TimeoutError:
            raise LiveSpeechError("deadline") from None
        except asyncio.CancelledError:
            if task.cancelled():  # barge-in or visit close, not our own caller going away
                raise LiveSpeechError("cancelled") from None
            raise
        except AdapterError as exc:
            raise LiveSpeechError(exc.code) from None
        finally:
            task.cancel()
            if visit.in_flight.get(line_id) is task:
                del visit.in_flight[line_id]
        if self._visits.get(visit_id) is not visit:
            raise LiveSpeechError("cancelled")  # the visit closed while the line was being made
        if len(audio.data) > MAX_LINE_BYTES:
            raise LiveSpeechError("too_large")
        visit.lines[line_id] = audio
        return audio

    def cancel(self, visit_id: str, line_id: str) -> bool:
        """Barge-in: stop the line if it is being made, drop it if it is ready."""
        visit = self._visits.get(visit_id)
        if visit is None:
            return False
        task = visit.in_flight.pop(line_id, None)
        if task is not None:
            task.cancel()
        return visit.lines.pop(line_id, None) is not None or task is not None

    def close_visit(self, visit_id: str) -> int:
        """The visit is over: every line of it is removed. Returns how many were held."""
        visit = self._visits.pop(visit_id, None)
        if visit is None:
            return 0
        for task in visit.in_flight.values():
            task.cancel()
        removed = len(visit.lines)
        visit.lines.clear()
        visit.in_flight.clear()
        return removed

    def sweep(self, older_than_s: float) -> int:
        """Remove visits opened more than ``older_than_s`` ago (never closed). Returns the count."""
        limit = time.monotonic() - older_than_s
        stale = [visit_id for visit_id, visit in self._visits.items() if visit.opened_at <= limit]
        for visit_id in stale:
            self.close_visit(visit_id)
        return len(stale)

    def _log(self, code: str, started: float, size: int) -> None:
        adapter = self.adapter.name if self.adapter is not None else "none"
        ms = int((time.perf_counter() - started) * 1000)
        log.info("live_speech", extra={"code": code, "adapter": adapter, "latency_ms": ms, "bytes": size})
