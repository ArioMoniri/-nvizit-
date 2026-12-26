"""Synthetic sounds for the sneeze detector (``voice/sneeze.py``): seeded, generated here, license-free.

Every sound is 16 kHz mono floats in [-1, 1], then PCM16 with :func:`pcm16`. Each family varies its shape
with a seed (level, length, brightness, the breath before it, the room's noise), so a test runs a set of each:

- sneezes: an optional voiced "ha-" breath in (0.3–0.8 s, rising), then one sharp broadband burst (hiss
  decaying over 60–180 ms), sometimes a "-şu" as it dies away;
- the negatives: coughs (one to three bursts, most darker, one in six as bright as a sneeze), speech (voiced
  vowels on a wandering pitch, with "ş", "s" and "t" in it), a loud word, a long "şşşt", a hand clap, a
  door's thud, monitor beeps, paper rustling.
"""

from __future__ import annotations

import math
import random
import struct

SR = 16000


def _rng(seed: int) -> random.Random:
    return random.Random(seed)  # noqa: S311 - test sounds, not a secret


def pcm16(samples: list[float]) -> bytes:
    return b"".join(struct.pack("<h", max(-32767, min(32767, int(v * 32767)))) for v in samples)


def silence(seconds: float) -> list[float]:
    return [0.0] * int(seconds * SR)


def _noise(rng: random.Random, n: int, bright: float) -> list[float]:
    """White noise through a first-order filter: ``bright`` near 1 high-passes (hiss), near 0 low-passes."""
    out, prev, y = [], 0.0, 0.0
    for _ in range(n):
        x = rng.uniform(-1, 1)
        if bright >= 0.5:
            y = bright * (y + x - prev)
        else:
            y = (1 - bright) * y + bright * x * 3
        prev = x
        out.append(y)
    return out


def room(rng: random.Random, samples: list[float], dbfs: float) -> list[float]:
    """The room's noise under a sound: soft broadband noise at ``dbfs`` RMS."""
    amp = 10 ** (dbfs / 20) * math.sqrt(3)
    return [s + amp * rng.uniform(-1, 1) for s in samples]


def voiced(
    rng: random.Random, seconds: float, f0: float, amp: float, *, rise: bool = False, jitter: float = 0.0
) -> list[float]:
    n = int(seconds * SR)
    out, phase = [], 0.0
    drift = rng.uniform(-jitter, jitter)
    for i in range(n):
        f = f0 * (1 + drift * i / n)
        phase += 2 * math.pi * f / SR
        env = (i / n if rise else min(1.0, i / 160, (n - i) / 160)) * amp
        out.append(
            env
            * (
                math.sin(phase)
                + 0.5 * math.sin(2 * phase)
                + 0.3 * math.sin(3 * phase)
                + 0.2 * math.sin(4 * phase)
            )
            / 2
        )
    return out


def burst(
    rng: random.Random, seconds: float, amp: float, *, bright: float, attack: float = 0.008, tau: float = 0.12
) -> list[float]:
    n = int(seconds * SR)
    raw = _noise(rng, n, bright)
    peak = max(1e-9, max(abs(v) for v in raw))
    out = []
    for i, v in enumerate(raw):
        t = i / SR
        env = min(1.0, t / attack) * math.exp(-max(0.0, t - attack) / tau)
        out.append(amp * env * v / peak)
    return out


def fricative(rng: random.Random, seconds: float, amp: float) -> list[float]:
    """An "ş" or "s": steady hiss with a soft start and end."""
    n = int(seconds * SR)
    raw = _noise(rng, n, 0.9)
    peak = max(1e-9, max(abs(v) for v in raw))
    return [amp * min(1.0, i / 400, (n - i) / 400) * v / peak for i, v in enumerate(raw)]


def sneeze(seed: int, *, inhale: bool | None = None) -> list[float]:
    """A sneeze; three in four have a voiced "haa-" breath in first, or as ``inhale`` says."""
    rng = _rng(seed)
    out = silence(0.3)
    drawn = rng.random() < 0.75
    if drawn if inhale is None else inhale:
        out += voiced(rng, rng.uniform(0.3, 0.8), rng.uniform(150, 260), rng.uniform(0.04, 0.12), rise=True)
        out += silence(rng.uniform(0.0, 0.1))
    blast = burst(
        rng,
        rng.uniform(0.25, 0.45),
        rng.uniform(0.35, 0.95),
        bright=rng.uniform(0.8, 0.92),
        tau=rng.uniform(0.06, 0.18),
    )
    if rng.random() < 0.4:  # the "-şu" heard as the blast dies away, inside it
        tail = fricative(rng, rng.uniform(0.08, 0.15), rng.uniform(0.05, 0.12))
        at = int(rng.uniform(0.08, 0.15) * SR)
        blast += [0.0] * max(0, at + len(tail) - len(blast))
        for i, v in enumerate(tail):
            blast[at + i] += v
    out += blast
    return room(rng, out + silence(0.8), rng.uniform(-62, -48))


def cough(seed: int) -> list[float]:
    rng = _rng(seed)
    out = silence(0.3)
    for _ in range(rng.choice((1, 2, 2, 3))):
        # Most coughs are darker than a sneeze (their energy sits lower); a hard one in six is as bright.
        bright = rng.uniform(0.6, 0.75) if rng.random() < 1 / 6 else rng.uniform(0.1, 0.45)
        out += burst(
            rng,
            rng.uniform(0.15, 0.3),
            rng.uniform(0.3, 0.8),
            bright=bright,
            attack=0.01,
            tau=rng.uniform(0.04, 0.09),
        )
        out += voiced(rng, rng.uniform(0.0, 0.08), rng.uniform(120, 220), 0.1)
        out += silence(rng.uniform(0.1, 0.25))
    return room(rng, out + silence(0.8), rng.uniform(-62, -48))


def word(seed: int, syllables: int) -> list[float]:
    """A short answer's shape («var», «evet», «hayır»): one to three syllables, sometimes with a consonant
    hiss."""
    rng = _rng(5000 + seed)
    amp, out = rng.uniform(0.05, 0.3), []
    for _ in range(syllables):
        if rng.random() < 0.3:
            out += fricative(rng, rng.uniform(0.06, 0.12), amp * 0.3)
        out += voiced(rng, rng.uniform(0.12, 0.25), rng.uniform(95, 240), amp, jitter=0.15)
    return out


def speech(seed: int, *, loud: bool = False) -> list[float]:
    """A few syllables: vowels on a wandering pitch, with "ş", "s" and a "t" between some of them."""
    rng = _rng(seed)
    out = silence(0.3)
    amp = rng.uniform(0.3, 0.7) if loud else rng.uniform(0.05, 0.3)
    for _ in range(rng.randint(2 if loud else 3, 7)):
        kind = rng.random()
        if kind < 0.3:
            out += fricative(rng, rng.uniform(0.06, 0.16), amp * rng.uniform(0.15, 0.4))
        elif kind < 0.4:
            out += silence(0.04) + burst(rng, 0.03, amp * 0.5, bright=0.85, tau=0.01)
        out += voiced(rng, rng.uniform(0.12, 0.3), rng.uniform(95, 240), amp, jitter=0.15)
    return room(rng, out + silence(0.8), rng.uniform(-62, -48))


def shush(seed: int) -> list[float]:
    rng = _rng(seed)
    return room(
        rng, silence(0.3) + fricative(rng, rng.uniform(0.8, 1.6), rng.uniform(0.2, 0.6)) + silence(0.8), -55
    )


def clap(seed: int) -> list[float]:
    rng = _rng(seed)
    return room(
        rng,
        silence(0.3)
        + burst(rng, 0.08, rng.uniform(0.5, 0.95), bright=0.88, attack=0.001, tau=0.012)
        + silence(0.8),
        -55,
    )


def door(seed: int) -> list[float]:
    rng = _rng(seed)
    return room(
        rng,
        silence(0.3)
        + burst(rng, 0.4, rng.uniform(0.5, 0.95), bright=0.08, attack=0.002, tau=0.1)
        + silence(0.8),
        -55,
    )


def beeps(seed: int) -> list[float]:
    rng = _rng(seed)
    f = rng.uniform(800, 2400)
    out = silence(0.3)
    for _ in range(3):
        out += [0.4 * math.sin(2 * math.pi * f * i / SR) for i in range(int(0.15 * SR))] + silence(0.15)
    return room(rng, out + silence(0.8), -55)


def rustle(seed: int) -> list[float]:
    rng = _rng(seed)
    out = silence(0.3)
    for _ in range(rng.randint(3, 6)):
        out += fricative(rng, rng.uniform(0.1, 0.3), rng.uniform(0.05, 0.25)) + silence(
            rng.uniform(0.02, 0.1)
        )
    return room(rng, out + silence(0.8), -55)


NEGATIVES = {
    "speech": speech,
    "loud_word": lambda s: speech(s, loud=True),
    "shush": shush,
    "clap": clap,
    "door": door,
    "beeps": beeps,
    "rustle": rustle,
}
