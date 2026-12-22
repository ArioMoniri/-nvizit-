/**
 * How the answer cards of one question are laid out (RB-68 round 11, after the owner's "the buttons' sizing and
 * shapes": neither the 2+1-centred grid nor one card per row). Pure: the component (Dock.tsx, `Options`) measures
 * the page and applies these rules; nothing here depends on the language or on the length of the names.
 *
 *  - ONE card size per screen and size step. The column count comes from the screen alone: two on a phone, a
 *    tablet and the portrait kiosk, three (four on a very wide one) beside her on the landscape kiosk. A larger
 *    size step never adds a column. Turkish and Arabic get the same grid, mirrored.
 *  - The picture area has one height per screen and step (tiles.css `--pic`): it grows with the step by the same
 *    factor as the text (`PICTURE_STEP`), so a larger setting never shrinks a picture.
 *  - An odd count leaves the last row short at its end (the start column first): nothing is centred on its own,
 *    nothing stretches over a row.
 *  - When the rows do not all fit, the box takes the room (at least one whole row; the next row shows its top as
 *    it is, never faded) and a labelled bar under it says there are more ("Diğer seçenekler").
 */

/** The picture area's height per size step, times the screen's base (tiles.css `--pz`): the text's factor, 1 / 1.15 / 1.3. */
export const PICTURE_STEP = [1, 1.15, 1.3] as const;

/** The narrowest card on the landscape kiosk, in rem at the designed size (times the text step). */
export const LANDSCAPE_CARD_REM = 11;

/**
 * Columns for a grid `gridW` CSS pixels wide. Portrait (phone, tablet, portrait kiosk): two. Landscape: three, four
 * when four cards of `LANDSCAPE_CARD_REM` (scaled by the text step) fit side by side. Never more at a larger step.
 */
export function columnsFor(landscape: boolean, gridW: number, rem: number, tz: number): number {
  if (!landscape) return 2;
  const fit = Math.floor(gridW / (LANDSCAPE_CARD_REM * rem * Math.max(1, tz)));
  return Math.max(3, Math.min(4, fit));
}

/** Empty places at the end of the last row. */
export const holes = (n: number, cols: number): number => (cols - (n % cols)) % cols;

/** Whole rows that fit in `room` CSS pixels (cards `card` tall, `gap` between rows), never fewer than one. */
export function wholeRows(room: number, card: number, gap: number): number {
  if (card <= 0) return 1;
  return Math.max(1, Math.floor((room + gap) / (card + gap)));
}

/** The height of a box that shows `rows` whole rows, its own padding `pad` included. */
export const rowsBox = (rows: number, card: number, gap: number, pad: number): number => Math.round(pad + rows * card + Math.max(0, rows - 1) * gap);

/** The optical size every object is brought to: its drawn area as a share of the picture area's height squared. */
const AREA = 0.5;
/** Room left around an object inside the picture area (width, height). */
const FIT_W = 0.9;
const FIT_H = 0.88;
/** A small object is never blown up more than this. */
const MAX_UP = 1.4;

/**
 * The transform that brings one object picture to the common optical size and centre (`box`: its drawn box
 * in its square, iconBoxes.ts). The picture's square is the area's height; `ratio` is the free width of the area
 * (less the chosen check's corner) over its height. Wide objects (a tray of glasses, two tablets) may use that
 * width, tall ones the height, every one the same area, its centre on the area's centre.
 */
export function fitPicture(box: readonly [number, number, number, number] | undefined, ratio: number): { scale: number; dx: number; dy: number } {
  if (!box) return { scale: 1, dx: 0, dy: 0 };
  const [cx, cy, w, h] = box;
  const scale = Math.min(MAX_UP, Math.sqrt(AREA / Math.max(0.01, w * h)), (FIT_W * Math.max(0.6, ratio)) / Math.max(0.01, w), FIT_H / Math.max(0.01, h));
  return { scale: Math.round(scale * 1000) / 1000, dx: Math.round((0.5 - cx) * 1000) / 10, dy: Math.round((0.5 - cy) * 1000) / 10 };
}

/** The first letter of a name, for the neutral mark of a card with no picture and no category (any script). */
export function initialOf(label: string, lang: string): string {
  const first = [...label.trim()][0] ?? "";
  return first.toLocaleUpperCase(lang);
}
