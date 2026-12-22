/**
 * How the answer cards of one question fill the room they have (RB-68 round 10). Pure: the component
 * (Dock.tsx, `Options`) measures each candidate in the page and keeps the first that fits.
 *
 * Every card of a question has one size and shape: equal columns, equal rows, the picture area one ratio.
 * The order of preference is a larger picture first, then more columns, and only then a scrolling grid
 * (whole rows and a deliberate peek of the next, with a fade and a "more" chevron): a card is never hidden
 * without a sign, and a name is never cut.
 *
 * No hole: a grid that would end one card short takes the keyboard ("Yazarak yanıtla") as its last card,
 * in the same shape; a column count that leaves two or more empty is never chosen while another fits.
 */

/** The picture area's width over its height, largest picture first (a set with pictures). */
export const PICTURE_RATIOS = [4 / 3, 3 / 2, 16 / 9, 2 / 1, 5 / 2, 3 / 1] as const;
/** A set without pictures: a band for the neutral mark. */
export const MARK_RATIOS = [5 / 2, 3 / 1, 4 / 1] as const;
/** The ratio a scrolling grid keeps: flat, so more whole rows show, the pictures still large enough to tell apart. */
export const SCROLL_RATIO = 2;

/** Empty places in the last row. */
export const holes = (n: number, cols: number): number => (cols - (n % cols)) % cols;

/**
 * Column counts to try, in order. Portrait (phone, tablet, portrait kiosk): two, three as a last resort
 * before scrolling. Landscape kiosk: as many as make whole rows (three for 3, 5, 6, 9; four for 4, 7, 8; five
 * cards in one row), then fewer. Never more columns than cards, and never a count that leaves two or more
 * places of the last row empty (the keyboard card fills one).
 */
export function columnChoices(n: number, landscape: boolean): number[] {
  if (n <= 2) return [Math.max(1, n)];
  const want = landscape ? (n === 4 || n === 7 || n === 8 || n > 9 ? [4, 3, 5, 2] : [3, 5, 4, 2]) : [2, 3];
  const ok = want.filter((c) => c <= n && holes(n, c) <= 1);
  return ok.length ? ok : [2];
}
/** Whether the keyboard fills the one hole of the last row. */
export const keyboardInGrid = (n: number, cols: number, typing: boolean): boolean => typing && holes(n, cols) === 1;

/**
 * The rows a scrolling grid shows: as many whole rows as fit with a peek of the next (`peek` of a card's
 * height) under a fade, never fewer than one. Returns the box height in CSS pixels.
 */
export function scrollBox(room: number, card: number, gap: number, pad: number, peek = 0.42): number {
  const row = card + gap;
  const whole = Math.max(1, Math.floor((room - pad - peek * card) / row));
  return Math.round(pad + whole * row + peek * card);
}

/** The optical size every object is brought to: its drawn area as a share of the picture area's height squared. */
const AREA = 0.5;
/** Room left around an object inside the picture area (width, height). */
const FIT_W = 0.9;
const FIT_H = 0.88;
/** A small object is never blown up more than this. */
const MAX_UP = 1.4;

/**
 * The transform that brings one object picture to the common optical size and centre (`box`: its drawn box
 * in its square, iconBoxes.ts). The picture's square is the area's height; `ratio` is the area's width over
 * its height. Wide objects (a tray of glasses, two tablets) may use the area's width, tall ones its height,
 * every one the same area, its centre on the area's centre.
 */
export function fitPicture(box: readonly [number, number, number, number] | undefined, ratio: number): { scale: number; dx: number; dy: number } {
  if (!box) return { scale: 1, dx: 0, dy: 0 };
  const [cx, cy, w, h] = box;
  const scale = Math.min(MAX_UP, Math.sqrt(AREA / Math.max(0.01, w * h)), (FIT_W * Math.max(1, ratio)) / Math.max(0.01, w), FIT_H / Math.max(0.01, h));
  return { scale: Math.round(scale * 1000) / 1000, dx: Math.round((0.5 - cx) * 1000) / 10, dy: Math.round((0.5 - cy) * 1000) / 10 };
}

/** The first letter of a name, for the neutral mark of a card with no picture and no category (any script). */
export function initialOf(label: string, lang: string): string {
  const first = [...label.trim()][0] ?? "";
  return first.toLocaleUpperCase(lang);
}
