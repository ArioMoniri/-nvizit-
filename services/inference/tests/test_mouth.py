"""Mouth envelopes (voice/mouth.py): the rule, the files, and clipbuild --mouth.

The two reference envelopes below are asserted by the booth's own implementation of the rule as well
(apps/patient-web/tests/unit/mouthEnvelope.test.ts): the pod's precomputed envelope and the one the browser
makes for live speech must agree.
"""

from __future__ import annotations

import io
import json
import math
import shutil
import wave

import pytest
from onvizit_inference import clipbuild
from onvizit_inference.hashing import sha256_bytes
from onvizit_inference.voice import mouth
from onvizit_inference.voice.storage import FsClipStore

R = mouth.RATE
#: 0.2 s silence, 0.4 s of a 220 Hz tone at half scale, 0.2 s silence.
TONE = (
    [0.0] * int(0.2 * R)
    + [0.5 * math.sin(2 * math.pi * 220 * i / R) for i in range(int(0.4 * R))]
    + [0.0] * int(0.2 * R)
)
TONE_LEVELS = "0000000000999999999999999999995321100000"
#: 0.1 s silence, then a 180 Hz tone alternating loud (0.4) and soft (0.05) every 0.1 s: syllables.
SYLLABLES = [0.0] * int(0.1 * R) + [
    (0.05 if (i // 1600) % 2 else 0.4) * math.sin(2 * math.pi * 180 * i / R) for i in range(int(0.6 * R))
]
SYLLABLE_LEVELS = "00000999995444499999544449999954444"


def test_the_rule_on_the_reference_signals():
    assert mouth.levels(TONE) == TONE_LEVELS
    assert mouth.levels(SYLLABLES) == SYLLABLE_LEVELS


def test_closed_before_and_after_the_voice_and_never_before_it_starts():
    lv = mouth.levels(TONE)
    first = lv.index("9")
    assert set(lv[:first]) == {"0"} and first == 10  # 0.2 s at 50 frames a second
    # It closes within 120 ms of the sound's end (6 frames).
    end = 30
    assert lv[end + 6 :].strip("0") == ""


def test_silence_and_empty_clips():
    assert mouth.levels([0.0] * 1600) == "00000"
    assert mouth.levels([]) == ""
    # A whisper below the gate is no speech.
    assert mouth.levels([0.0005 * math.sin(i) for i in range(1600)]) == "00000"


def test_pcm16_round_trip():
    pcm = b"".join(int(x * 32767).to_bytes(2, "little", signed=True) for x in TONE)
    assert mouth.levels(mouth.from_pcm16(pcm)) == TONE_LEVELS


def wav_of(samples: list[float]) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(R)
        w.writeframes(b"".join(int(x * 32767).to_bytes(2, "little", signed=True) for x in samples))
    return buf.getvalue()


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg decodes the clips")


@needs_ffmpeg
async def test_build_writes_each_envelope_once(tmp_path):
    audio = wav_of(TONE)
    sha = "a" * 64
    written, kept = await mouth.build([(sha, audio), ("not-a-key", audio)], tmp_path)
    assert (written, kept) == (1, 0)
    doc = json.loads((tmp_path / f"{sha}.json").read_text())
    assert doc == {
        "schema": 1,
        "fps": 50,
        "duration": 0.8,
        "audio_sha256": sha256_bytes(audio),
        "levels": TONE_LEVELS,
    }
    # The same audio again: kept; other audio for the key (a re-rendered clip): written again.
    assert await mouth.build([(sha, audio)], tmp_path) == (0, 1)
    other = wav_of(SYLLABLES)
    assert await mouth.build([(sha, other)], tmp_path) == (1, 0)
    assert json.loads((tmp_path / f"{sha}.json").read_text())["levels"] == SYLLABLE_LEVELS


@needs_ffmpeg
def test_command_line(tmp_path, capsys):
    (tmp_path / "clips").mkdir()
    (tmp_path / "clips" / f"{'b' * 64}.mp3").write_bytes(wav_of(TONE))
    assert mouth.main(["--clips", str(tmp_path / "clips"), "--out", str(tmp_path / "mouth")]) == 0
    assert "1 written" in capsys.readouterr().out
    assert json.loads((tmp_path / "mouth" / f"{'b' * 64}.json").read_text())["levels"] == TONE_LEVELS


@needs_ffmpeg
async def test_clipbuild_mouth_makes_the_envelopes_of_the_manifest(tmp_path):
    store = FsClipStore(tmp_path / "store")
    here, gone = "c" * 64, "d" * 64
    await store.put(here, wav_of(TONE))
    written, kept, missing = await clipbuild.build_mouths({here: {}, gone: {}}, store, tmp_path / "mouth")
    assert (written, kept, missing) == (1, 0, 1)
    assert json.loads((tmp_path / "mouth" / f"{here}.json").read_text())["levels"] == TONE_LEVELS
    assert clipbuild.parse_args(["--mouth", str(tmp_path / "m")]).mouth == tmp_path / "m"


def test_vidas_clip_key_matches_the_protocols_rule():
    """Owner decision 177: Vida's clips have their own key; clipbuild and the api compute it alike."""
    from onvizit_inference.hashing import clip_key
    from onvizit_protocols.compiler import clip_sha256, normalise_clip_text, speaker_clip_sha256

    for lang, text in (("tr", "Ağrınız ne kadar sürüyor?"), ("en", "How long does the pain last?")):
        spoken = normalise_clip_text(text, lang)
        assert clip_key(spoken, lang) == clip_sha256(spoken, lang)
        assert clip_key(spoken, lang, "vida") == speaker_clip_sha256(spoken, lang, "vida")
        assert clip_key(spoken, lang, "vida") != clip_key(spoken, lang)
        assert clip_key(spoken, lang, "vela") == speaker_clip_sha256(spoken, lang, "vela")
