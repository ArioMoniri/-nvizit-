import type { PageTrack } from "./mascot";

/**
 * RB-62, the notepad scene as pure functions: Viva lifts her notepad and turns it to the screen (her own
 * clip), the summary is laid onto its page, and the stage camera moves in until the page is large enough
 * to read; on close the camera moves out and she lowers it again (the end of the same file plays the lift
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

/** Playback rate of the lift: a little quicker than she was filmed, so the page is up in about 1.4 s. */
export const LIFT_RATE = 1.25;
/** Playback rate of the way down. */
export const LOWER_RATE = 1.4;
/** The camera move in (clip seconds after the page faces the screen) and its length (clip seconds). */
export const CAMERA_IN = { after: 0.25, length: 0.8 } as const;
/** On close: the writing goes first, then the camera moves out while she starts lowering it (clip seconds). */
export const CAMERA_OUT = { ink: 0.16, length: 0.6 } as const;
/** The writing comes onto the page as it turns flat (clip seconds after `shown`). */
export const INK_IN = 0.3;

const clamp01 = (n: number) => Math.min(1, Math.max(0, n));
/** Smooth in and out (the camera never jerks at either end). */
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
 * Where the page ends up on the screen: centred, as large as the screen allows at the page's own shape,
 * no wider than a comfortable reading width (a phone: the whole width less a margin).
 */
export function pageTarget(view: { w: number; h: number }, page: PageTrack): Rect {
  const aspect = page.rect[2] / page.rect[3];
  const side = view.w < 600 ? 12 : 32;
  const vpad = view.w < 600 ? 16 : 24;
  // A landscape kiosk keeps a little more of her in the frame (the type is the same size either way).
  const max = view.w < 600 ? Infinity : view.h > view.w ? (view.w < 1000 ? 540 : 680) : 600;
  const w = Math.max(160, Math.min(view.w - 2 * side, (view.h - 2 * vpad) * aspect, max));
  const h = w / aspect;
  return { x: (view.w - w) / 2, y: Math.max(vpad / 2, (view.h - h) / 2), w, h };
}

export type PadMode = "show" | "hide" | "still";

/** How far the scene is at clip time `t`: the camera (0 at rest, 1 on the page) and the writing (0..1). */
export function padAt(mode: PadMode, page: PageTrack, t: number): { camera: number; ink: number; page: Rect } {
  if (mode === "still") return { camera: 1, ink: 1, page: pageAt(page, page.flat) };
  if (mode === "show") {
    return {
      camera: ease((t - page.shown - CAMERA_IN.after) / CAMERA_IN.length),
      ink: clamp01((t - page.shown) / INK_IN),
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
export const arrivedAt = (page: PageTrack) => page.shown + CAMERA_IN.after + CAMERA_IN.length + 0.05;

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
