"""Mascot animation states, behaviour per line type, barge-in and the fallback ladder (RB-34)."""

from __future__ import annotations

import pytest

from onvizit_protocols.expression import LineSource
from onvizit_protocols.mascot_states import (
    BARGE_IN,
    LOOP_STATES,
    VIDEO_START_TIMEOUT_MS,
    MascotState,
    SpeechRung,
    behaviour_for,
    fallback_ladder,
    video_eligible,
)

S = MascotState


def test_state_set_is_closed():
    assert [s.value for s in MascotState] == [
        "idle",
        "speaking",
        "listening_notes",
        "look_up",
        "checking_notes",
    ]
    # every state but speaking is a silent loop or one-shot; speaking is a lip-synced line
    assert set(LOOP_STATES) == set(MascotState) - {S.SPEAKING}


@pytest.mark.parametrize(
    ("source", "lead_in", "after"),
    [
        # she stops writing and looks up when she asks a pack question, then writes while the patient answers
        (LineSource("question", kind="yes_no"), S.LOOK_UP, S.LISTENING_NOTES),
        (LineSource("question", kind="free_text"), S.LOOK_UP, S.LISTENING_NOTES),
        (LineSource("option", kind="single_choice"), None, S.LISTENING_NOTES),
        # before a follow-up she glances at her notes and asks from them
        (LineSource("model_followup"), S.CHECKING_NOTES, S.LISTENING_NOTES),
        (LineSource("clarify_template", kind="yes_no"), S.CHECKING_NOTES, S.LISTENING_NOTES),
        (LineSource("phrase", kind="clarify"), S.CHECKING_NOTES, S.LISTENING_NOTES),
        # statements: no lead-in, back to idle
        (LineSource("phrase", kind="greeting"), None, S.IDLE),
        (LineSource("phrase", kind="closing", ref="done"), None, S.IDLE),
        (LineSource("red_script"), None, S.IDLE),
        (LineSource("patient_story"), S.CHECKING_NOTES, S.IDLE),
        # a phrase that asks for a reply
        (LineSource("phrase", kind="instruction", ref="not_heard"), None, S.LISTENING_NOTES),
        (LineSource("phrase", kind="confirm"), None, S.LISTENING_NOTES),
    ],
)
def test_behaviour_per_line_type(source, lead_in, after):
    b = behaviour_for(source)
    assert (b.lead_in, b.speak, b.after) == (lead_in, S.SPEAKING, after)
    assert b.sequence == tuple(s for s in (lead_in, S.SPEAKING, after) if s is not None)


def test_barge_in_contract():
    # owner decision 10c: speech and video stop at once, she listens and writes, the line is not replayed
    assert BARGE_IN.state is S.LISTENING_NOTES
    assert BARGE_IN.replay is False
    assert 0 < BARGE_IN.fade_ms <= 200
    assert BARGE_IN.applies_to == ("cached_clip", "live_tts", "mascot_video")


@pytest.mark.parametrize(
    ("source", "eligible"),
    [
        (LineSource("question", kind="yes_no"), True),
        (LineSource("clarify_template"), True),
        (LineSource("red_script"), True),
        (LineSource("phrase", kind="greeting"), True),
        # never sent to a generator
        (LineSource("phrase", kind="confirm", template=True), False),
        (LineSource("option"), False),
        (LineSource("model_followup"), False),
        (LineSource("patient_story"), False),
        (LineSource("other"), False),
    ],
)
def test_only_fixed_signed_lines_may_be_rendered(source, eligible):
    assert video_eligible(source) is eligible


R = SpeechRung


@pytest.mark.parametrize(
    ("kwargs", "ladder"),
    [
        (dict(has_video=True, has_audio=True), (R.VIDEO, R.POSE_AUDIO, R.POSE_TEXT)),
        # a line with no cached video (for example a model-phrased follow-up spoken by live TTS)
        (dict(has_video=False, has_audio=True), (R.POSE_AUDIO, R.POSE_TEXT)),
        (dict(has_video=False, has_audio=False), (R.POSE_TEXT,)),
        # a video is useless without its voice line
        (dict(has_video=True, has_audio=False), (R.POSE_TEXT,)),
        # calm mode or reduced motion: never video
        (dict(has_video=True, has_audio=True, calm=True), (R.POSE_AUDIO, R.POSE_TEXT)),
    ],
)
def test_fallback_ladder(kwargs, ladder):
    assert fallback_ladder(**kwargs) == ladder


def test_ladder_always_ends_on_text_and_has_a_start_deadline():
    for v in (True, False):
        for a in (True, False):
            for c in (True, False):
                assert fallback_ladder(has_video=v, has_audio=a, calm=c)[-1] is R.POSE_TEXT
    assert VIDEO_START_TIMEOUT_MS == 400
