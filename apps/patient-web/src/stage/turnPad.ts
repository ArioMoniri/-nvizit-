import { MANIFEST } from "./mascot";

/**
 * #440 (decision 210): Viva's summary on the sharp notepad clips. `notepad_turn` is her turn of the notepad
 * to the viewer in one continuous camera move-in (a full-frame clip, portrait and landscape), `notepad_full`
 * the sharp still of the notepad filling the frame. Both are on the booth's page colour, so the picture is
 * fitted to the screen on that colour with no edge. The page rectangle of the turn's last frame and of the
 * still (fractions of the frame: x, y, w, h) lets the still lie exactly over the clip's end, and the summary
 * is written inside the still's page.
 */
export type Frac = [number, number, number, number];
export interface TurnFiles {
  clip: string;
  still: string;
  /** Pixel size of the frame (the still's; the clip has the same aspect). */
  size: [number, number];
  page: Frac;
  lastPage: Frac;
  /**
   * Kit 3f.2 (owner finding 10): the still is the clip's own last frame (`last_frame`, its exact pixels), so the
   * page is written on the very picture the clip ends on: no other picture comes over it, nothing snaps.
   */
  matched: boolean;
}
export interface TurnScene {
  portrait: TurnFiles;
  landscape: TurnFiles;
  background: string;
  duration: number;
}

type Raw = Record<string, unknown> | undefined;
const frac = (v: unknown): Frac | null => (Array.isArray(v) && v.length === 4 && v.every((n) => typeof n === "number") ? (v as Frac) : null);

/** The scene from a manifest, or null when either clip is missing (the booth then uses `notepad_show`). */
export function turnScene(scenes: Record<string, unknown> | undefined = MANIFEST.scenes as Record<string, unknown> | undefined): TurnScene | null {
  const turn = scenes?.notepad_turn as Raw;
  const full = scenes?.notepad_full as Raw;
  if (!turn || !full) return null;
  const tl = turn.landscape as Raw;
  const fl = full.landscape as Raw;
  const size = full.size as [number, number] | undefined;
  const lsize = fl?.size as [number, number] | undefined;
  const p = frac(full.page);
  const lp = frac(full.landscape_page);
  const last = frac(turn.last_page);
  const llast = frac(turn.landscape_last_page);
  if (typeof turn.file !== "string" || typeof full.file !== "string" || !size || !p || !last) return null;
  // Kit 3f.2: the clip's last frame as the still where the manifest has it (its own size, its page the clip's
  // last page); else the sharp still `notepad_full`, a picture of its own laid over the clip's end.
  const own = (raw: Raw, clip: string, lastPage: Frac, still: string, stillSize: [number, number], page: Frac): TurnFiles => {
    const csize = raw?.size as [number, number] | undefined;
    return typeof raw?.last_frame === "string" && Array.isArray(csize) && csize.length === 2
      ? { clip, still: raw.last_frame, size: csize, page: lastPage, lastPage, matched: true }
      : { clip, still, size: stillSize, page, lastPage, matched: false };
  };
  const portrait = own(turn, turn.file, last, full.file, size, p);
  const landscape: TurnFiles = typeof tl?.file === "string" && typeof fl?.file === "string" && lsize && lp && llast ? own(tl, tl.file, llast, fl.file, lsize, lp) : portrait;
  return { portrait, landscape, background: typeof full.background === "string" ? full.background : "#f5f5f3", duration: typeof turn.duration === "number" ? turn.duration : 5.2 };
}

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/**
 * Where the frame is drawn on a screen of `view` (px) and where its page lands. Cover (the frame fills the
 * screen, cropped) when the whole page then stays on the screen inside `margin`, else contain (the frame
 * whole, the rest of the screen in the page colour, which is the frame's own background).
 */
export function fit(view: { w: number; h: number }, size: [number, number], page: Frac, margin = 8): { frame: Rect; page: Rect; mode: "cover" | "contain" } {
  const place = (s: number) => {
    const w = size[0] * s;
    const h = size[1] * s;
    const frame = { x: (view.w - w) / 2, y: (view.h - h) / 2, w, h };
    return { frame, page: { x: frame.x + page[0] * w, y: frame.y + page[1] * h, w: page[2] * w, h: page[3] * h } };
  };
  const cover = place(Math.max(view.w / size[0], view.h / size[1]));
  const inside = cover.page.x >= margin && cover.page.y >= margin && cover.page.x + cover.page.w <= view.w - margin && cover.page.y + cover.page.h <= view.h - margin;
  if (inside) return { ...cover, mode: "cover" };
  return { ...place(Math.min(view.w / size[0], view.h / size[1])), mode: "contain" };
}

/** The clip's files for a screen: landscape on a screen wider than tall. */
export const filesFor = (scene: TurnScene, view: { w: number; h: number }): TurnFiles => (view.w > view.h ? scene.landscape : scene.portrait);

/** How long the camera takes from the clip's last frame onto the still's page (ms, ease-out; never a cut). */
export const ZOOM_MS = 520;
/** The still and the writing come over the zoomed clip in this long (ms). */
export const CROSSFADE_MS = 260;

/**
 * Kit 3f.1 (owner): the camera move from the turn's last frame onto the sharp still. A uniform scale and a
 * move of the clip (drawn at `frame`, transform origin at its top left) that lays its page `from` (on the
 * screen) onto the still's page `to`: the same width, the top edges and the centres across together (the
 * landscape clip's page runs off the foot of its frame, so its top is the edge both pictures share).
 */
export function zoomOnto(frame: Rect, from: Rect, to: Rect): { s: number; tx: number; ty: number } {
  const s = to.w / from.w;
  // p' = frame.origin + s (p - frame.origin) + t, for the top centre of the page.
  const cx = from.x + from.w / 2;
  const tx = to.x + to.w / 2 - (frame.x + s * (cx - frame.x));
  const ty = to.y - (frame.y + s * (from.y - frame.y));
  return { s, tx, ty };
}

/**
 * Kit 3f.1: the still as large as its page can be with the page whole on the screen (inside `margin`), the page
 * centred; the rest of the frame runs off the screen, on the page colour it was drawn on. Larger than cover
 * or contain alike: the camera then moves in from the clip's last frame (portrait, phone), and the notes are
 * at their largest.
 */
export function fitPage(view: { w: number; h: number }, size: [number, number], page: Frac, margin = 8): { frame: Rect; page: Rect } {
  const k = Math.min((view.w - 2 * margin) / (page[2] * size[0]), (view.h - 2 * margin) / (page[3] * size[1]));
  const w = size[0] * k;
  const h = size[1] * k;
  const pw = page[2] * w;
  const ph = page[3] * h;
  const px = (view.w - pw) / 2;
  const py = (view.h - ph) / 2;
  return { frame: { x: px - page[0] * w, y: py - page[1] * h, w, h }, page: { x: px, y: py, w: pw, h: ph } };
}
