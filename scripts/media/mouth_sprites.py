#!/usr/bin/env python3
"""Mouth shapes for the audio-driven talking state, cut from the characters' own bundled clips.

A line with no lip-synced video is said over the character's idle loop, and her mouth opens and closes with
the voice (apps/patient-web/src/stage/MouthLayer.tsx, driven by the clip's mouth envelope). This script makes
what that layer draws, from the clips already in apps/patient-web/public/stage/clips (nothing is rendered or
generated: every pixel comes from those videos):

- the idle loop's head motion: for every frame of the idle clip, the affine map (2x3) from its first frame
  to that frame, found by ECC image alignment of the lower face (the mouth itself left out), so a mouth drawn
  in the first frame's place follows the head;
- three open mouths (slightly, half and wide open), taken from the frames of the speaking loop where the mouth
  is open that much, aligned onto the idle loop's first frame, colour-matched to it at the rim and feathered
  out, as WebP with alpha.

Writes <clips>/mouth/<who>-<n>.webp and <clips>/mouth/mouth.json, by idle clip key:
``{"box": [x, y, w, h], "sprites": [files], "fps": 25, "track": [[a, b, c, d, tx, ty], ...]}``: ``box`` is
where the sprites go in the first frame (fractions of the square frame); ``track[i]`` maps the first frame to
frame i (x' = a*x + c*y + tx, y' = b*x + d*y + ty, translation in fractions of the frame).

Needs numpy, opencv-python and Pillow (a developer's machine; nothing of it runs on the pod). Run from the
repo root after a character's idle or speaking clip changes:

    python3 scripts/media/mouth_sprites.py
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
CLIPS = ROOT / "apps" / "patient-web" / "public" / "stage" / "clips"


@dataclass(frozen=True)
class Who:
    name: str
    idle: str
    speaking: str
    #: The closed mouth in the idle loop's first frame (pixels of the 720 frame): centre and half size.
    mouth: tuple[int, int, int, int]
    #: The lower face used to follow the head (x0, y0, x1, y1).
    face: tuple[int, int, int, int]
    #: Half axes of the sprite's opaque core (covers the closed lips and the widest open mouth) and of the
    #: ellipse it has faded out at (kept off the nose and the jaw line).
    core: tuple[int, int] = (44, 24)
    feather: tuple[int, int] = (56, 36)


CAST = (
    Who("viva", "idle", "speaking", (366, 294, 36, 18), (280, 170, 455, 345), (40, 17), (50, 27)),
    Who("vida", "colleague_idle", "colleague_speaking", (360, 265, 38, 18), (275, 150, 450, 330)),
)
SPRITE_HALF = (58, 38)  # half the sprite's size (pixels of the 720 frame)


def frames(mp4: Path) -> list[np.ndarray]:
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp4), f"{tmp}/%04d.png"], check=True)  # noqa: S603, S607
        return [cv2.imread(str(p)) for p in sorted(Path(tmp).glob("*.png"))]


def ellipse(shape: tuple[int, int], c: tuple[float, float], r: tuple[float, float]) -> np.ndarray:
    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]].astype(np.float32)
    return ((xx - c[0]) / r[0]) ** 2 + ((yy - c[1]) / r[1]) ** 2


MARGIN = 40  # pixels around the lower face that the head may move into


def align(ref: np.ndarray, img: np.ndarray, who: Who, init: np.ndarray) -> np.ndarray:
    """The 2x3 map W (full-frame pixels) from ref to img, img(W(p)) ~ ref(p), over the lower face, the mouth
    left out. ECC runs on the face's crop (with a margin) of both frames, for speed."""
    x0, y0, x1, y1 = who.face
    cx0, cy0, cx1, cy1 = x0 - MARGIN, y0 - MARGIN, x1 + MARGIN, y1 + MARGIN
    tpl = cv2.cvtColor(ref, cv2.COLOR_BGR2GRAY)[cy0:cy1, cx0:cx1].astype(np.float32)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)[cy0:cy1, cx0:cx1].astype(np.float32)
    mx, my, rx, ry = who.mouth
    mask = np.zeros(tpl.shape, np.uint8)
    mask[MARGIN : MARGIN + y1 - y0, MARGIN : MARGIN + x1 - x0] = 1
    mask[ellipse(tpl.shape, (mx - cx0, my - cy0), (rx * 1.6, ry * 2.2)) <= 1] = 0
    # W_crop = S^-1 W S, with S the shift from crop to frame coordinates.
    shift = np.array([[1, 0, cx0], [0, 1, cy0], [0, 0, 1]], np.float64)
    full = np.vstack([init, [0, 0, 1]]).astype(np.float64)
    w = (np.linalg.inv(shift) @ full @ shift)[:2].astype(np.float32)
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5)
    _, w = cv2.findTransformECC(tpl, gray, w, cv2.MOTION_AFFINE, crit, mask, 3)
    return (shift @ np.vstack([w, [0, 0, 1]]).astype(np.float64) @ np.linalg.inv(shift))[:2]


def openness(aligned: np.ndarray, who: Who) -> int:
    """The dark inside of the mouth, in the mouth's place: how far the jaw is open (teeth alone, a smile, do
    not count)."""
    mx, my, rx, ry = who.mouth
    roi = aligned[my - ry - 8 : my + ry + 8, mx - rx : mx + rx]
    hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
    return int((hsv[..., 2] < 95).sum())


def sprite(aligned: np.ndarray, ref: np.ndarray, who: Who) -> Image.Image:
    mx, my, _, _ = who.mouth
    hx, hy = SPRITE_HALF
    box = (slice(my - hy, my + hy), slice(mx - hx, mx + hx))
    part = aligned[box].astype(np.float32)
    rc = np.sqrt(ellipse(part.shape[:2], (hx, hy), who.core))
    re_ = np.sqrt(ellipse(part.shape[:2], (hx, hy), who.feather))
    ring = (rc > 1) & (re_ <= 1)
    # Colour-matched to the idle face at the rim, so the feathered edge does not show.
    gain = ref[box].astype(np.float32)[ring].mean(axis=0) / np.maximum(part[ring].mean(axis=0), 1)
    part = np.clip(part * gain, 0, 255)
    # Opaque inside the core ellipse, smoothly to nothing at the feather ellipse (along each ray).
    ratio = np.maximum(rc / np.maximum(re_, 1e-6), 1 + 1e-6)
    u = np.clip((rc - 1) / (ratio - 1), 0, 1)
    alpha = 1 - u * u * (3 - 2 * u)
    rgba = np.dstack([part[..., ::-1], alpha * 255]).astype(np.uint8)
    return Image.fromarray(rgba, "RGBA")


def build(who: Who, manifest: dict, out: Path, entries: dict) -> None:
    clips = manifest["clips"]
    idle = frames(ROOT / "apps" / "patient-web" / "public" / clips[who.idle]["file"].lstrip("/"))
    talk = frames(ROOT / "apps" / "patient-web" / "public" / clips[who.speaking]["file"].lstrip("/"))
    ref = idle[0]
    size = ref.shape[1]
    eye = np.eye(2, 3, dtype=np.float32)
    track, w = [], eye
    for img in idle:
        w = align(ref, img, who, w)
        track.append(w.copy())
    scored, w = [], eye
    for img in talk:
        w = align(ref, img, who, w)
        aligned = cv2.warpAffine(
            img, w.astype(np.float32), (size, size), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
        )
        scored.append((openness(aligned, who), aligned))
    closed = openness(ref, who)
    opened = sorted((s for s in scored if s[0] > closed + 20), key=lambda s: s[0])
    picks = [opened[min(len(opened) - 1, int(q * len(opened)))] for q in (0.25, 0.6, 0.95)]
    out.mkdir(parents=True, exist_ok=True)
    files = []
    for n, (_, aligned) in enumerate(picks, start=1):
        name = f"{who.name}-{n}.webp"
        sprite(aligned, ref, who).save(out / name, "WEBP", quality=92, method=6)
        files.append(f"/stage/clips/mouth/{name}")
    mx, my, _, _ = who.mouth
    hx, hy = SPRITE_HALF
    r4 = lambda v: round(float(v), 4)  # noqa: E731
    entries[who.idle] = {
        "box": [r4((mx - hx) / size), r4((my - hy) / size), r4(2 * hx / size), r4(2 * hy / size)],
        "sprites": files,
        "fps": 25,
        "track": [
            [r4(m[0, 0]), r4(m[1, 0]), r4(m[0, 1]), r4(m[1, 1]), r4(m[0, 2] / size), r4(m[1, 2] / size)]
            for m in track
        ],
    }
    print(f"{who.name}: {len(track)} frames tracked, open mouths from {len(opened)} of {len(talk)} frames")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--clips", type=Path, default=CLIPS)
    args = p.parse_args()
    manifest = json.loads((args.clips / "manifest.json").read_text(encoding="utf-8"))
    entries: dict = {}
    for who in CAST:
        build(who, manifest, args.clips / "mouth", entries)
    text = json.dumps({"version": 1, "clips": entries}, indent=1)
    # One line per number list (the track is 154 rows of six).
    text = re.sub(
        r"\[\s*(-?[0-9.e-]+(?:,\s*-?[0-9.e-]+)*)\s*\]",
        lambda m: "[" + re.sub(r",\s*", ", ", m.group(1)) + "]",
        text,
    )
    (args.clips / "mouth" / "mouth.json").write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
