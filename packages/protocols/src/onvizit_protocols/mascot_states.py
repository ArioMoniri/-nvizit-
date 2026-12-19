"""Mascot animation states, what she does around each kind of line, and how a line is spoken.

She is the one taking the pre-visit: she writes notes while the patient speaks, stops writing and looks
up when she asks a question, and before a follow-up she glances at her notes and asks from them.

The state set is closed. ``speaking`` is a lip-synced line; every other state is a silent loop or a short
one-shot. No mascot file carries sound of its own: the only sound is the voice line.

This module is the contract shared by the build (which lines may get a video), the API (what to send per
line) and the booth player (what to show when a line has no cached video). It holds no I/O.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from onvizit_protocols.expression import LineSource


class MascotState(StrEnum):
    IDLE = "idle"
    SPEAKING = "speaking"
    LISTENING_NOTES = "listening_notes"  # writes while the patient speaks or types
    LOOK_UP = "look_up"  # stops writing and looks at the camera before a question
    CHECKING_NOTES = "checking_notes"  # glances at the notepad before a follow-up, then asks


LOOP_STATES = tuple(s for s in MascotState if s is not MascotState.SPEAKING)


@dataclass(frozen=True)
class Behaviour:
    lead_in: MascotState | None  # short one-shot before the line
    after: MascotState  # what she does when the line has ended
    speak: MascotState = MascotState.SPEAKING

    @property
    def sequence(self) -> tuple[MascotState, ...]:
        return tuple(s for s in (self.lead_in, self.speak, self.after) if s is not None)


_FOLLOW_UP_KINDS = frozenset({"clarify", "reask"})
# Phrases that ask the patient for a reply, by kind or by id.
_ASKING_KINDS = frozenset({"clarify", "reask", "confirm"})
_ASKING_PHRASES = frozenset({"narrative_prompt", "not_heard"})


def behaviour_for(source: LineSource) -> Behaviour:
    origin = source.origin
    if origin == "question":
        return Behaviour(MascotState.LOOK_UP, MascotState.LISTENING_NOTES)
    if origin in ("model_followup", "clarify_template"):
        return Behaviour(MascotState.CHECKING_NOTES, MascotState.LISTENING_NOTES)
    if origin == "option":
        return Behaviour(None, MascotState.LISTENING_NOTES)
    if origin == "patient_story":
        return Behaviour(MascotState.CHECKING_NOTES, MascotState.IDLE)
    if origin == "phrase":
        lead_in = MascotState.CHECKING_NOTES if source.kind in _FOLLOW_UP_KINDS else None
        asks = source.kind in _ASKING_KINDS or source.ref in _ASKING_PHRASES
        return Behaviour(lead_in, MascotState.LISTENING_NOTES if asks else MascotState.IDLE)
    return Behaviour(None, MascotState.IDLE)


@dataclass(frozen=True)
class BargeIn:
    """The patient may interrupt her in every mode. When the patient starts to speak or taps, speech and
    video stop at once with a short fade, she switches to ``state``, and the interrupted line is not
    played again unless the patient asks for it."""

    state: MascotState = MascotState.LISTENING_NOTES
    fade_ms: int = 120
    replay: bool = False
    applies_to: tuple[str, ...] = ("cached_clip", "live_tts", "mascot_video")


BARGE_IN = BargeIn()

_RENDERABLE = frozenset({"question", "clarify_template", "red_script", "phrase"})


def video_eligible(source: LineSource) -> bool:
    """Only a fixed signed line may be rendered as video. Never sent to a generator: option labels,
    templates with per-session slots, follow-up questions phrased at run time, the patient story."""
    return source.origin in _RENDERABLE and not source.template


class SpeechRung(StrEnum):
    VIDEO = "video"  # cached lip-synced video, played with the voice line
    POSE_AUDIO = "pose_audio"  # rest pose of the expression + voice line + mouth shapes from audio level
    POSE_TEXT = "pose_text"  # rest pose; the text is on screen anyway


# A video that has not started within this time gives way to the next rung.
VIDEO_START_TIMEOUT_MS = 400


def fallback_ladder(*, has_video: bool, has_audio: bool, calm: bool = False) -> tuple[SpeechRung, ...]:
    """The rungs to try, in order, for one line. A line with no cached video (a follow-up phrased at run
    time and spoken by live TTS, an option label, another language) starts on ``pose_audio``. The video
    is silent, so without the voice line it is not used. ``calm`` is the admin switch or the reduced
    motion setting. The last rung always works."""
    rungs: list[SpeechRung] = []
    if has_audio:
        if has_video and not calm:
            rungs.append(SpeechRung.VIDEO)
        rungs.append(SpeechRung.POSE_AUDIO)
    rungs.append(SpeechRung.POSE_TEXT)
    return tuple(rungs)
