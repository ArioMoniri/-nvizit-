"""Letter-level timing (voice/alignment.py): the provider's alignment, the forced aligner and the estimate.

The forced aligner is checked on a few pack lines whose true letter times are known: frame scores are made
from those times (the acoustic model's output for that speech, with noise), and the aligner must give the
letters back. The highlighted letter at time t (``char_at``) is then compared with the truth. The estimate
(the on-prem voice, no timestamps) is checked against speech timed by a different, jittered duration model
for its error bound. The same lines, times and probes are the shared fixture the booth's own lookup
(apps/patient-web/src/lib/charAlign.ts) is tested on: ``ONVIZIT_UPDATE_FIXTURES=1`` rewrites it.
"""

from __future__ import annotations

import json
import math
import os
import random
from pathlib import Path

import pytest
from onvizit_inference.voice import alignment
from onvizit_inference.voice.alignment import AlignmentError, CharAlignment
from onvizit_protocols.spoken import to_spoken_tr

FIXTURE = Path(__file__).resolve().parents[3] / "apps/patient-web/tests/fixtures/readalong.json"

# Public pack and research-passage lines (no patient data). Spoken forms (digits as words).
LINES = [
    to_spoken_tr("Göğüs ağrınız dinlenirken başladı ve 20 dakikadan uzun sürdü mü?"),
    "Bu nefes darlığı, durup dinlendiğiniz halde devam etti mi?",
    "Dönüşte yağmur başladı; şemsiyem yanımda olmadığı için biraz ıslandım.",
    "Parkın yanındaki pazardan kırmızı domates, yeşil biber ve bir kilo üzüm aldım.",
]
FRAME_MS = 20.0


def speech(text: str, seed: int) -> tuple[list[float], list[float], float]:
    """True letter (start, end) times of ``text`` said by a jittered duration model, and the clip length.

    Not the estimate's model: vowels 70-130 ms, consonants 45-95 ms, a word gap 0-40 ms, a comma 180-320 ms,
    a full stop 280-450 ms, 60-200 ms of silence before and 120-300 ms after."""
    rnd = random.Random(seed)  # noqa: S311 - test data
    at = rnd.uniform(60, 200)
    starts: list[float] = []
    ends: list[float] = []
    for ch in text:
        low = ch.lower()
        if ch.isspace():
            d = rnd.uniform(0, 40)
        elif ch in ",;:":
            d = rnd.uniform(180, 320)
        elif ch in ".!?":
            d = rnd.uniform(280, 450)
        elif low in "aeıioöuüâîû":
            d = rnd.uniform(70, 130)
        elif ch.isalpha():
            d = rnd.uniform(45, 95)
        else:
            d = 0.0
        starts.append(at)
        ends.append(at + d)
        at += d
    return starts, ends, at + rnd.uniform(120, 300)


LABELS = {
    label: i for i, label in enumerate("- a i e n o u t s r m k l d g h y b p w c v j z f ' q x".split())
}


def emissions(
    text: str, starts: list[float], ends: list[float], duration: float, seed: int
) -> list[list[float]]:
    """Frame log-probabilities an acoustic model gives for this speech: each spoken letter's label is the
    most likely in its frames (0.55-0.9, the rest spread with noise), blank elsewhere."""
    rnd = random.Random(seed)  # noqa: S311 - test data
    frames = math.ceil(duration / FRAME_MS)
    want = [0] * frames
    for ch, s, e in zip(text, starts, ends, strict=True):
        r = alignment.romanise(ch)
        if not r or e <= s:
            continue
        a, b = int(s // FRAME_MS), max(int(s // FRAME_MS), int((e - 1) // FRAME_MS))
        mid = (a + b) // 2
        for f in range(a, b + 1):
            # the letter peaks at its middle frames, as CTC models do, blank around it
            want[f] = LABELS[r] if abs(f - mid) <= max(0, (b - a) // 2 - 1) or f == mid else want[f]
    out = []
    for f in range(frames):
        top = rnd.uniform(0.55, 0.9)
        rest = [rnd.random() for _ in LABELS]
        rest[want[f]] = 0
        k = (1 - top) / (sum(rest) or 1)
        probs = [p * k for p in rest]
        probs[want[f]] = top
        out.append([math.log(max(p, 1e-9)) for p in probs])
    return out


def truth_at(starts: list[float], ms: float) -> int:
    idx = -1
    for i, s in enumerate(starts):
        if s <= ms:
            idx = i
    return idx


def spoken_letter(text: str, i: int) -> int:
    """The spoken letter a highlight at ``i`` stands for: in a pause (space, comma) the last letter said."""
    while i > 0 and not alignment.romanise(text[i]):
        i -= 1
    return i


# ---- the provider's alignment --------------------------------------------------------------------------


def test_provider_alignment_is_kept_in_whole_milliseconds() -> None:
    text = "Merhaba, ben Viva."
    reply = {
        "characters": list(text),
        "character_start_times_seconds": [round(0.05 * i + 0.1, 3) for i in range(len(text))],
        "character_end_times_seconds": [round(0.05 * i + 0.15, 3) for i in range(len(text))],
    }
    al = alignment.from_elevenlabs(reply, text, "eleven_v4")
    assert al.source == "provider" and al.text == text
    assert al.starts_ms[:3] == (100, 150, 200) and al.ends_ms[0] == 150
    assert al.char_at(99) == -1 and al.char_at(100) == 0 and al.char_at(175) == 1
    assert CharAlignment.from_json(json.loads(json.dumps(al.as_json()))) == al


def test_provider_alignment_for_another_text_is_refused() -> None:
    reply = {
        "characters": list("abc"),
        "character_start_times_seconds": [0, 0.1, 0.2],
        "character_end_times_seconds": [0.1, 0.2, 0.3],
    }
    with pytest.raises(AlignmentError):
        alignment.from_elevenlabs(reply, "abd")
    with pytest.raises(AlignmentError):
        alignment.from_elevenlabs({"characters": "abc"}, "abc")


def test_a_malformed_file_is_refused() -> None:
    good = alignment.estimate("Evet.", 1000).as_json()
    for bad in (
        {**good, "format": "x"},
        {**good, "starts_ms": good["starts_ms"][:-1]},
        {**good, "starts_ms": list(reversed(good["starts_ms"]))},
        {**good, "source": "guessed"},
        {**good, "starts_ms": [0.5] * len(good["starts_ms"])},
    ):
        with pytest.raises(AlignmentError):
            CharAlignment.from_json(bad)


# ---- the forced aligner ---------------------------------------------------------------------------------


def test_ctc_viterbi_finds_a_clear_path() -> None:
    lp = [
        [math.log(p) for p in row]
        for row in ([0.9, 0.05, 0.05], [0.1, 0.8, 0.1], [0.8, 0.1, 0.1], [0.1, 0.1, 0.8])
    ]
    assert alignment.ctc_viterbi(lp, [1, 2]) == [(1, 1), (3, 3)]
    with pytest.raises(AlignmentError):
        alignment.ctc_viterbi(lp[:1], [1, 2])


def test_repeated_letters_need_a_blank_between_them() -> None:
    # "ll": the path must leave the first l through a blank before the second
    lp = [[math.log(p) for p in row] for row in ([0.1, 0.8, 0.1], [0.6, 0.3, 0.1], [0.1, 0.8, 0.1])]
    assert alignment.ctc_viterbi(lp, [1, 1]) == [(0, 0), (2, 2)]


@pytest.mark.parametrize("n", range(len(LINES)))
def test_forced_alignment_lights_the_letter_being_said(n: int) -> None:
    text = LINES[n]
    starts, ends, duration = speech(text, seed=n)
    al = alignment.forced(
        text, emissions(text, starts, ends, duration, seed=100 + n), FRAME_MS, LABELS, duration_ms=duration
    )
    assert al.source == "forced" and len(al.starts_ms) == len(text)
    probes = list(range(0, int(duration), 10))

    def near(t: int) -> set[int]:  # the letter said within 40 ms of t
        return {spoken_letter(text, truth_at(starts, t + d)) for d in range(-40, 41, 10)}

    hits = sum(spoken_letter(text, al.char_at(t)) in near(t) for t in probes)
    assert hits / len(probes) >= 0.98, f"{hits}/{len(probes)}"
    # every spoken letter starts within two frames of when it is really said
    worst = max(abs(al.starts_ms[i] - starts[i]) for i, ch in enumerate(text) if alignment.romanise(ch))
    assert worst <= 2 * FRAME_MS + 1


# ---- the estimate (no timestamps) ----------------------------------------------------------------------


def test_estimate_spans_the_clip_in_order() -> None:
    al = alignment.estimate(LINES[1], 4000)
    assert al.source == "estimated"
    assert al.starts_ms[0] == 120 and al.ends_ms[-1] <= 4000 - 200
    assert list(al.starts_ms) == sorted(al.starts_ms)
    # a vowel takes longer than a consonant, a comma longer than a vowel
    i_b, i_u = LINES[1].index("B"), LINES[1].index("u")
    comma = LINES[1].index(",")
    durations = [e - s for s, e in zip(al.starts_ms, al.ends_ms, strict=True)]
    assert durations[comma] > durations[i_u] > durations[i_b]


def test_estimate_error_bound() -> None:
    """Against 40 jittered readings of the pack lines (rate varying ±30 % letter by letter, pauses and
    silences of their own): each letter the estimate starts is within 2 % of the clip of when it is said at
    the median, 4 % at the 95th percentile and 6 % at worst (about 50, 150 and 250 ms on these 4-7 s lines);
    the word lit is the word being said most of the time and never more than one word away."""
    errors: list[float] = []
    ms: list[float] = []
    word_hits = word_near = probes_n = 0
    for seed in range(40):
        text = LINES[seed % len(LINES)]
        starts, _, duration = speech(text, seed=1000 + seed)
        al = alignment.estimate(text, duration)
        gaps = [abs(a - b) for a, b, ch in zip(al.starts_ms, starts, text, strict=True) if ch.isalpha()]
        ms += gaps
        errors += [g / duration for g in gaps]
        words = [i for i, ch in enumerate(text) if not ch.isspace() and (i == 0 or text[i - 1].isspace())]

        def word(i: int, words: list[int] = words) -> int:
            return max([k for k, w in enumerate(words) if w <= i], default=0)

        for t in range(0, int(duration), 25):
            a, b = word(max(0, al.char_at(t))), word(max(0, truth_at(starts, t)))
            word_hits += a == b
            word_near += abs(a - b) <= 1
            probes_n += 1
    errors.sort()
    ms.sort()
    assert errors[len(errors) // 2] <= 0.02
    assert errors[int(len(errors) * 0.95)] <= 0.04
    assert errors[-1] <= 0.06
    assert ms[int(len(ms) * 0.95)] <= 200
    assert word_hits / probes_n >= 0.75, word_hits / probes_n
    assert word_near / probes_n >= 0.99, word_near / probes_n


# ---- the shared fixture ---------------------------------------------------------------------------------


def fixture() -> dict[str, object]:
    clips = []
    for n, text in enumerate(LINES):
        starts, ends, duration = speech(text, seed=n)
        al = alignment.forced(
            text,
            emissions(text, starts, ends, duration, seed=100 + n),
            FRAME_MS,
            LABELS,
            duration_ms=duration,
        )
        probes = [[t, al.char_at(t)] for t in range(0, int(duration), 37)]
        est = alignment.estimate(text, round(duration))
        clips.append(
            {
                "alignment": al.as_json(),
                "probes": probes,
                "estimate": {
                    "duration_ms": round(duration),
                    "starts_ms": list(est.starts_ms),
                    "ends_ms": list(est.ends_ms),
                },
            }
        )
    return {"note": "written by services/inference/tests/test_voice_alignment.py", "clips": clips}


def test_shared_fixture_is_current() -> None:
    body = json.dumps(fixture(), ensure_ascii=False, separators=(",", ":")) + "\n"
    if os.environ.get("ONVIZIT_UPDATE_FIXTURES") == "1":
        FIXTURE.parent.mkdir(parents=True, exist_ok=True)
        FIXTURE.write_text(body, encoding="utf-8")
    assert FIXTURE.read_text(encoding="utf-8") == body, "re-run with ONVIZIT_UPDATE_FIXTURES=1"
