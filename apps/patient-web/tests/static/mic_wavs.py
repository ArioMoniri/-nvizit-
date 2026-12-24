"""C-VERIFY-3F: the fake-microphone WAVs used by verifyHearing.spec.ts and verifyBarge.spec.ts.

    python3 apps/patient-web/tests/static/mic_wavs.py OUT_DIR

writes OUT_DIR/noise.wav (6 s of steady room noise: pink-ish noise plus a 50 Hz hum, about -20 dBFS),
OUT_DIR/silent.wav (4 s of digital silence) and OUT_DIR/cough.wav (12 s: 0.6 s of a 140 Hz harmonic voice at
a speaking level at 3.0 s, silence otherwise). Chromium loops the file given to
--use-file-for-fake-audio-capture (the specs read it from MIC_FILE).
"""

from __future__ import annotations

import math
import random
import struct
import sys
from pathlib import Path

RATE = 48_000


def _wav(path: Path, samples: list[float]) -> None:
    data = b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in samples)
    head = b"RIFF" + struct.pack("<I", 36 + len(data)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
    path.write_bytes(head + b"data" + struct.pack("<I", len(data)) + data)


def noise() -> list[float]:
    random.seed(1)
    b = 0.0
    out = []
    for i in range(RATE * 6):
        b = 0.97 * b + 0.03 * random.uniform(-1, 1)
        out.append(0.1 * random.uniform(-1, 1) + 2.0 * b + 0.05 * math.sin(2 * math.pi * 50 * i / RATE))
    return out


def cough() -> list[float]:
    out = []
    for i in range(RATE * 12):
        t = i / RATE
        v = 0.0
        if 3.0 <= t < 3.6:
            v = sum(math.sin(2 * math.pi * 140 * h * t + h) / h for h in range(1, 7))
            v *= (0.4 + 0.6 * max(0.0, math.sin(2 * math.pi * 4 * t))) * 0.35
        out.append(v)
    return out


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ".")
    out.mkdir(parents=True, exist_ok=True)
    _wav(out / "noise.wav", noise())
    _wav(out / "silent.wav", [0.0] * (RATE * 4))
    _wav(out / "cough.wav", cough())
    print(f"wrote {out}/noise.wav, silent.wav, cough.wav")
