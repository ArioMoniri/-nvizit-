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
  const portrait: TurnFiles = { clip: turn.file, still: full.file, size, page: p, lastPage: last };
  const landscape: TurnFiles =
    typeof tl?.file === "string" && typeof fl?.file === "string" && lsize && lp && llast ? { clip: tl.file, still: fl.file, size: lsize, page: lp, lastPage: llast } : portrait;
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
