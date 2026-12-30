"""
2.5D Viva (demo, off by default): splits her own still (public/stage/viva.jpg) into the layers the 2.5D rig moves.

    python3 asset-src/avatar25d/split_viva.py [public/stage/viva.jpg] [public/stage/avatar25d]

Made in-house from the one picture, with no generation:
  body.webp   everything but her head, with her neck continued up under the chin (so a head turn never shows a gap)
  head.webp   her head, hair, ears and bun, with the drawn mouth taken out (the rig draws the mouth: 15 shapes)
  rig.json    where things are (pixels of the 720 x 720 picture): the head's pivot, each eye's lid curves
              (top and bottom of the eye, column by column) for blinking, the mouth's place and size, sampled
              colours of her lips and mouth.

The landmarks below were measured on viva.jpg (720 x 720); the curves and colours are found from the picture.
"""
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage

SRC = Path(sys.argv[1] if len(sys.argv) > 1 else "public/stage/viva.jpg")
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "public/stage/avatar25d")
OUT.mkdir(parents=True, exist_ok=True)

# --- measured landmarks (pixels of the 720 x 720 still) ---
JAW = [(330, 326), (340, 327), (362, 332), (385, 327), (400, 320)]   # under her chin, over the neck only
HEAD_BOTTOM = 345          # nothing of the head is below this row (the scarf starts here)
NECK_X = (336, 394)        # the neck's columns just under the chin
NECK_ROW = 338             # a row of clean neck skin, copied upward under the chin
NECK_TOP = 286             # how far up the neck is continued (under the jaw)
PIVOT = (365, 338)         # the head turns about the top of her neck
EYES = {"right": (294, 211, 342, 247), "left": (378, 207, 430, 244)}   # boxes: x0, y0, x1, y1 (her right is on the viewer's left)
MOUTH_BOX = (329, 279, 407, 306)   # the drawn lips, taken out of the head
MOUTH_LINE = [(341, 288), (352, 293), (366, 295.5), (380, 293.5), (393, 286)]   # the line between her lips (a smile)

im = Image.open(SRC).convert("RGB")
W, H = im.size
rgb = np.asarray(im).astype(np.float32)

# --- alpha: the white background, found from the picture's edges (the white shirt is enclosed, so it stays) ---
light = (rgb.min(axis=2) > 236) & (rgb.max(axis=2) - rgb.min(axis=2) < 14)
lab, _ = ndimage.label(light)
edge_labels = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
bg = np.isin(lab, list(edge_labels))
bg = ndimage.binary_opening(bg, iterations=1)
alpha = (~bg).astype(np.float32)
# A soft, slightly pulled-in edge (the picture's anti-aliased rim is whitish).
alpha = ndimage.binary_erosion(alpha > 0.5, iterations=1).astype(np.float32)
alpha = np.asarray(Image.fromarray((alpha * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.9))).astype(np.float32) / 255

# --- the head: everything above the jaw curve under her face (hair, ears and bun included), never below HEAD_BOTTOM ---
yy, xx = np.mgrid[0:H, 0:W]
jx = np.array([p[0] for p in JAW], np.float32)
jy = np.array([p[1] for p in JAW], np.float32)
jaw_y = np.interp(xx, jx, jy, left=HEAD_BOTTOM, right=HEAD_BOTTOM)
in_face_cols = (xx >= jx[0]) & (xx <= jx[-1])
head = (yy < HEAD_BOTTOM) & np.where(in_face_cols, yy < jaw_y, True)
# Soften the cut along the jaw by 1.5 px so it reads as a drawn edge, not a stair.
head_soft = np.asarray(Image.fromarray((head * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))).astype(np.float32) / 255
head_alpha = alpha * head_soft

# --- body: the picture without the head; under the head, her neck continued upward (and nothing else) ---
body_rgb = rgb.copy()
body_alpha = alpha * (1 - head_soft)
x0, x1 = NECK_X
neck_row = rgb[NECK_ROW, x0:x1]
for y in range(NECK_TOP, NECK_ROW):
    # A little darker toward the top: the shadow under her chin.
    k = 1 - 0.12 * (NECK_ROW - y) / (NECK_ROW - NECK_TOP)
    body_rgb[y, x0:x1] = neck_row * k
    edge = np.ones(x1 - x0, np.float32)
    ramp = np.linspace(0, 1, 4)
    edge[:4] = ramp
    edge[-4:] = ramp[::-1]
    body_alpha[y, x0:x1] = np.maximum(body_alpha[y, x0:x1], edge)

# --- the mouth: taken out of the head and filled with the skin around it (a smooth membrane fill) ---
mx0, my0, mx1, my1 = MOUTH_BOX
cx, cy = (mx0 + mx1) / 2, (my0 + my1) / 2
rx, ry = (mx1 - mx0) / 2, (my1 - my0) / 2
hole = ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 < 1
face_rgb = rgb.copy()
sub = (slice(my0 - 4, my1 + 4), slice(mx0 - 4, mx1 + 4))
f = face_rgb[sub].copy()
m = hole[sub]
known = ~m
# Initial guess: the mean of the ring around the hole; then relax toward a harmonic fill.
ring = ndimage.binary_dilation(m, iterations=2) & ~m
f[m] = f[ring].mean(axis=0)
for _ in range(1500):
    avg = (np.roll(f, 1, 0) + np.roll(f, -1, 0) + np.roll(f, 1, 1) + np.roll(f, -1, 1)) / 4
    f[m] = avg[m]
# Keep a hint of the skin's grain: a faint copy of the texture just above the mouth.
face_rgb[sub] = np.where(known[..., None], face_rgb[sub], f)

# --- eyes: per column, the top and bottom of the eye (white, iris and lashes are not skin) ---
def eye_curves(box, n=24):
    x0, y0, x1, y1 = box
    patch = rgb[y0:y1, x0:x1]
    r, g, b = patch[..., 0], patch[..., 1], patch[..., 2]
    v = patch.max(axis=2)
    eye = ((r - b) < 22) | (v < 150)
    eye = ndimage.binary_opening(eye, iterations=1)
    lab, n_lab = ndimage.label(eye)
    if n_lab > 1:
        sizes = ndimage.sum(eye, lab, range(1, n_lab + 1))
        eye = lab == (1 + int(np.argmax(sizes)))
    eye = ndimage.binary_fill_holes(ndimage.binary_closing(eye, iterations=2))
    cols = np.where(eye.any(axis=0))[0]
    ex0, ex1 = int(cols.min()), int(cols.max())
    xs = np.linspace(ex0, ex1, n)
    top, bot = [], []
    for x in xs:
        c = eye[:, int(round(x))]
        rows = np.where(c)[0]
        top.append(float(y0 + rows.min()))
        bot.append(float(y0 + rows.max() + 1))
    # The lid closes onto a line a little above the eye's lowest point (where the lower lashes are).
    return {"x0": float(x0 + ex0), "x1": float(x0 + ex1 + 1), "top": top, "bottom": bot}

eyes = {k: eye_curves(v) for k, v in EYES.items()}

def sample(xy, r=2):
    x, y = int(xy[0]), int(xy[1])
    return [round(float(c) / 255, 4) for c in rgb[y - r:y + r + 1, x - r:x + r + 1].reshape(-1, 3).mean(axis=0)]

# Lip colours from the still: the lower lip's body, the upper lip, and the line between them.
lip_lower = sample((366, 299))
lip_upper = sample((358, 291), 1)
line_dark = sample((366, 295), 1)
skin = sample((366, 309))

# --- write the layers: the head cropped to its box (smaller texture), the body whole ---
def save(rgbarr, a, path, box=None):
    out = np.dstack([np.clip(rgbarr, 0, 255), np.clip(a * 255, 0, 255)]).astype(np.uint8)
    img = Image.fromarray(out, "RGBA")
    if box:
        img = img.crop(box)
    img.save(path, "WEBP", quality=92, method=6)
    return img.size

ha = head_alpha > 0.002
ys, xs = np.where(ha)
HB = (int(xs.min()) - 2, int(ys.min()) - 2, int(xs.max()) + 3, int(ys.max()) + 3)
save(face_rgb, head_alpha, OUT / "head.webp", HB)
save(body_rgb, body_alpha, OUT / "body.webp")

rig = {
    "size": [W, H],
    "headBox": HB,
    "pivot": PIVOT,
    "eyes": eyes,
    "mouth": {"center": [366, 293], "halfWidth": 27.5, "line": MOUTH_LINE, "box": MOUTH_BOX},
    "colors": {"lipLower": lip_lower, "lipUpper": lip_upper, "line": line_dark, "skin": skin},
}
(OUT / "rig.json").write_text(json.dumps(rig, indent=1))
print(json.dumps({k: rig[k] for k in ("headBox", "pivot", "colors")}), {k: (v["x0"], v["x1"]) for k, v in eyes.items()})
