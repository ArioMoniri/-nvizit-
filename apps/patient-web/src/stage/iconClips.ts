/**
 * Tap clips of the answer tiles (`stage.icon_animations`, default off; never under reduced motion). Each picture
 * has a short image-to-video clip made from its own still (Kling 4.5, first and last frame = the still, so the
 * clip starts and ends on exactly what the tile shows; joins checked per clip ≤ 2 %, RENDERS.txt). The clip
 * sits over the still in the tile's well and plays once when the tile is tapped; at the end the still is back.
 *
 * `after`: a clip that ends on a different still (the glass of "Ara sıra" filling up). The selected tile keeps
 * that after-frame; deselecting crossfades back in 120 ms (wine never flows back up).
 *
 * Two files per clip, both bundled (nothing fetched): a WebM (VP9 with alpha, edges feathered into the well)
 * for Chromium, and an opaque MP4 (H.264) on the tile colour for Safari, which has no alpha VP9.
 */
export interface IconClip {
  /** the still the selected tile keeps, when the clip ends somewhere else */
  after?: string;
}

const CLIPS: Readonly<Record<string, IconClip>> = Object.fromEntries(
  [
    "battery", "bed", "bee", "blossom", "box", "bp-monitor", "brain", "cane", "capsules", "car", "cat", "chair", "chem-flask",
    "child-diarrhoea", "child-vomiting", "cig-lit", "cig-snapped", "condom", "constipation", "detergent", "diarrhoea", "dog",
    "droplets", "dry-lips", "duster", "egg", "envelope-sealed", "fish", "germs", "glass-3", "glass-7", "glass-empty", "glasses",
    "glasses-aura", "gloves", "glucose-meter", "heart", "herb", "ice-bag", "insulin-pen", "iud", "kidney", "light-glare", "liver",
    "lotion", "lungs", "mannequin-bend", "mannequin-rise", "mannequin-stand", "match", "medicine", "milk", "moon-light", "mosquito",
    "nausea", "nausea-face", "no-smoking", "pad", "peanuts", "pet-bowl", "pill-dial", "pillow", "plaster", "plate", "pregnancy-test",
    "ring", "rubbing-alcohol", "salad", "scale", "shirt", "shrimp", "sign-man", "sign-woman", "sneakers", "sofa", "softener",
    "speech-broken", "stairs", "stethoscope", "syringe", "tablets", "thermometer", "top", "vise", "vomiting",
    // RB-69: the pictures of groups A, B and C (icon-coverage-2026-12-22.md)
    "pulse-heart", "pin-pad", "dart-pad", "glass-shard", "mallet-pad", "deep-pad", "ripple-pad", "peach-bruise",
    "balloon-tight", "tuning-fork", "ribbon", "mannequin-cane", "mannequin-fallen", "tingle-hand", "spirit-level",
    "belly-glow", "liner-drop", "back-scratcher", "stairs-sofa", "heart-ecg", "heart-pillow", "mannequin-arm",
    "mannequin-grip", "cal-today", "cal-few-days", "cal-week", "cal-two-weeks", "cal-month", "cal-year", "cal-one-dot",
    "cal-month-few", "cal-week-few", "cal-every-day", "cal-dots-even", "cal-dots-scattered", "mannequin-one-foot",
    "skin-cracked", "skin-blister", "skin-scaly", "skin-red", "skin-bump", "skin-spot", "skin-scab", "bolt",
    "stopwatch", "hourglass", "clock-ring", "dial-low", "dial-mid", "dial-high", "lamp-blink", "lamp-steady",
    "ecg-even", "ecg-uneven", "ecg-even-long", "ecg-uneven-long", "cup-clear", "cup-coloured", "caps-leaf",
    "caps-wilted", "vax-card-full", "vax-card-gaps",
  ].map((n) => [n, {}]),
);
const AFTER: Readonly<Record<string, IconClip>> = { "glass-1": { after: "glass-1-after" } };

/** The clip of a picture, if it has one. */
export function iconClip(icon: string): IconClip | null {
  return AFTER[icon] ?? CLIPS[icon] ?? null;
}

/** Every picture that has a clip (for the bundle test). */
export const ICON_CLIP_NAMES: readonly string[] = [...Object.keys(CLIPS), ...Object.keys(AFTER)].sort();

/** How long a clip plays (all are made 1.5 s); the answer waits for it. */
export const CLIP_MS = 1500;

export const clipSrc = (icon: string, kind: "webm" | "mp4") => `/stage/icons/clips/${icon}.${kind}`;
