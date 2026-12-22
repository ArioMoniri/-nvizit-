import type { PageTrack } from "./mascot";

/**
 * RB-62, the notepad scene as pure functions: Viva lifts her notepad and turns it to the screen (her own
 * clip), the summary is laid onto its page, and the stage camera moves in until her face and the notepad
 * fill the screen (`framing`: her eyes in view, never past `ZOOM_CAP`); on close the camera moves out and she lowers it again (the end of the same file plays the lift
 * backwards). Everything is a function of the clip's own time, so the page and the writing on it move with
 * her hands even when the video runs late; the view (stage/Notepad.tsx) only reads the clip's clock and
 * applies the numbers.
 */

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** Playback rate of the lift: about as she was filmed, so the turn of the notepad reads as a turn. */
export const LIFT_RATE = 1.1;
/** Playback rate of the way down. */
export const LOWER_RATE = 1.4;
/**
 * The camera move in: from the start of the lift (`lead` clip seconds before the page faces the screen) to
 * the moment the page holds flat, one even ease over the whole raise (round 3: no step at the turn; round 4:
 * it lands with the page, so nothing grows or moves once the writing is on).
 */
export const CAMERA_IN = { lead: 0.9, length: 1.7 } as const;
/** On close: the writing goes first, then the camera moves out over most of the way down (clip seconds). */
export const CAMERA_OUT = { ink: 0.16, length: 1.25 } as const;
/**
 * The writing comes onto the page only once the page is square to the screen: from `lead` clip seconds
 * before it holds flat, over `length` (round 3: it came while the notepad was still angled).
 */
export const INK_IN = { lead: 0.25, length: 0.3 } as const;

/**
 * Round 3 (artist): the clip is never shown above this many times its own resolution (the scarf weave, the
 * jacket and her fingers stay as sharp as the type over them), and her eyes stay in the picture.
 */
export const ZOOM_CAP = 1.35;
/**
 * Round 4 (kiosk): on a screen 900 px wide or more the notepad is the picture (about half the screen): the
 * camera may go to this many times the clip's resolution, where the sharper picture of the held pose (twice
 * the clip's resolution around the page) lies over her figure while she holds it.
 */
export const ZOOM_CAP_LARGE = 2.4;
/** The cap for a screen (see ZOOM_CAP, ZOOM_CAP_LARGE). */
export const zoomCap = (view: { w: number }) => (view.w >= 900 ? ZOOM_CAP_LARGE : ZOOM_CAP);
/** The clip's own resolution (px per side of its square frame). */
export const CLIP_PX = 1440;
/**
 * Her face and her notepad in the clip's frame (shares of the square, from the top): the top of the
 * picture at her brow, just over her eyes (0.30; round 4: the brow may crop, as on a phone), the top of her
 * head, the foot of the notepad with her fingers, and the width kept for the notepad and her thumbs.
 */
export const FRAME = { eyesTop: 0.282, head: 0.07, padFoot: 0.822, handsWide: 0.27, phoneTop: 0.335, phoneWide: 0.25 } as const;
/**
 * Round 4 (phone): under 600 px across the page is the picture, not her face: the top of the picture just
 * under her eyes (her smile, the scarf and her hands in view), so every section and what comes next fit on
 * the page at 16px and more (with her eyes in view it was about 220 px wide and half of it scrolled).
 */
const frameFor = (view: { w: number }) => (view.w < 600 ? { top: FRAME.phoneTop, wide: FRAME.phoneWide } : { top: FRAME.eyesTop, wide: FRAME.handsWide });

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));
/** The camera's ease: an even start and landing (smoothstep). */
export const ease = (n: number) => {
  const t = clamp01(n);
  return t * t * (3 - 2 * t);
};

/** The page's place in the frame at clip time `t` (fractions of the frame), from the tracked samples. */
export function pageAt(page: PageTrack, t: number): Rect {
  const [x, y, w, h] = page.rect;
  const flat = { x, y, w, h };
  const tr = page.track;
  if (!tr.length || t >= page.flat) return flat;
  if (t <= tr[0]![0]) return { x: tr[0]![1], y: tr[0]![2], w: tr[0]![3], h: tr[0]![4] };
  for (let i = 1; i < tr.length; i += 1) {
    const b = tr[i]!;
    if (t <= b[0]) {
      const a = tr[i - 1]!;
      const f = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
      const at = (k: 1 | 2 | 3 | 4) => a[k] + (b[k] - a[k]) * f;
      return { x: at(1), y: at(2), w: at(3), h: at(4) };
    }
  }
  return flat;
}

/**
 * Her figure on the screen with the notepad up: `s` the side of her square frame, `x`, `y` its top left.
 * As large as the room allows with her eyes in the picture over the notepad and the notepad above the tools
 * (`reserve` px kept free at the foot of the screen), never more than `zoomCap` times the clip's own
 * resolution, and no wider than the notepad and her fingers across the screen. Centred across; down the
 * screen her head to the notepad's foot centred when it all fits, else the notepad's foot on the tools
 * (her eyes then at the top).
 */
export function framing(view: { w: number; h: number }, reserve = 0): { s: number; x: number; y: number } {
  const vpad = view.w < 600 ? 8 : 16;
  const room = Math.max(120, view.h - reserve - 2 * vpad);
  const fr = frameFor(view);
  const s = Math.max(240, Math.min(zoomCap(view) * CLIP_PX, room / (FRAME.padFoot - fr.top), view.w / fr.wide));
  const fits = s * (FRAME.padFoot - FRAME.head) <= room;
  const y = fits ? vpad + (room - s * (FRAME.padFoot - FRAME.head)) / 2 - FRAME.head * s : vpad + room - FRAME.padFoot * s;
  return { s, x: view.w / 2 - 0.5 * s, y };
}

/** Where the page ends up on the screen with her figure framed (`framing`): its place in her frame, scaled. */
export function pageTarget(view: { w: number; h: number }, page: PageTrack, reserve = 0): Rect {
  const f = framing(view, reserve);
  const [, py, pw, ph] = page.rect;
  // Across, the page itself is centred (her frame is centred on her, the page a little to one side).
  const x = view.w / 2 - (pw * f.s) / 2;
  return { x, y: f.y + py * f.s, w: pw * f.s, h: ph * f.s };
}

export type PadMode = "show" | "hide" | "still";

/** How far the scene is at clip time `t`: the camera (0 at rest, 1 on the page) and the writing (0..1). */
export function padAt(mode: PadMode, page: PageTrack, t: number): { camera: number; ink: number; page: Rect } {
  if (mode === "still") return { camera: 1, ink: 1, page: pageAt(page, page.flat) };
  if (mode === "show") {
    return {
      camera: ease((t - (page.shown - CAMERA_IN.lead)) / CAMERA_IN.length),
      ink: clamp01((t - (page.flat - INK_IN.lead)) / INK_IN.length),
      page: pageAt(page, t),
    };
  }
  const back = t - page.back[0];
  return {
    camera: 1 - ease((back - CAMERA_OUT.ink * 0.5) / CAMERA_OUT.length),
    ink: 1 - clamp01(back / CAMERA_OUT.ink),
    // The way down is the lift backwards: the same page, read from the other end.
    page: pageAt(page, page.flat - back),
  };
}

/** The clip time at which the scene has fully arrived (the camera on the page): a tap skips to here. */
export const arrivedAt = (page: PageTrack) => page.shown - CAMERA_IN.lead + CAMERA_IN.length + 0.05;

/**
 * The camera: a scale about the page's resting centre and a move of that centre to the target's, both at
 * `camera` (0..1). Returns the transforms for her figure (origin at its top left) and for the sheet laid
 * out at `target` (origin at its top left), so that at 1 the page fills the target exactly and the sheet
 * stands untransformed.
 */
export function cameraAt(box: { x: number; y: number; s: number }, page: PageTrack, now: Rect, target: Rect, camera: number): { figure: string; sheet: string; scale: number } {
  const rest = { x: box.x + page.rect[0] * box.s, y: box.y + page.rect[1] * box.s, w: page.rect[2] * box.s, h: page.rect[3] * box.s };
  const k = target.w / rest.w;
  const c = 1 + (k - 1) * camera;
  const rc = { x: rest.x + rest.w / 2, y: rest.y + rest.h / 2 };
  const move = { x: (target.x + target.w / 2 - rc.x) * camera, y: (target.y + target.h / 2 - rc.y) * camera };
  const map = (p: { x: number; y: number }) => ({ x: rc.x + (p.x - rc.x) * c + move.x, y: rc.y + (p.y - rc.y) * c + move.y });
  // Her figure: p' = E + d + c (p - E), so d = map(E) - E.
  const e = map({ x: box.x, y: box.y });
  const figure = `translate(${(e.x - box.x).toFixed(2)}px, ${(e.y - box.y).toFixed(2)}px) scale(${c.toFixed(4)})`;
  // The page on screen now: its place in the frame at this moment, through the camera.
  const q0 = map({ x: box.x + now.x * box.s, y: box.y + now.y * box.s });
  const sw = (now.w * box.s * c) / target.w;
  const sh = (now.h * box.s * c) / target.h;
  const still = camera >= 1 && Math.abs(sw - 1) < 0.004 && Math.abs(sh - 1) < 0.004 && Math.abs(q0.x - target.x) < 0.75 && Math.abs(q0.y - target.y) < 0.75;
  const sheet = still ? "none" : `translate(${(q0.x - target.x).toFixed(2)}px, ${(q0.y - target.y).toFixed(2)}px) scale(${sw.toFixed(4)}, ${sh.toFixed(4)})`;
  return { figure, sheet, scale: c };
}
