/**
 * How the answer cards of one question are laid out (RB-68 round 11, after the owner's "the buttons' sizing and
 * shapes": neither the 2+1-centred grid nor one card per row). Pure: the component (Dock.tsx, `Options`) measures
 * the page and applies these rules; nothing here depends on the language or on the length of the names.
 *
 *  - ONE card size per screen and size step. The column count comes from the screen alone: two on a phone,
 *    three on a tablet and the portrait kiosk, three (four on a very wide one) beside her on the landscape kiosk. A larger
 *    size step never adds a column. Turkish and Arabic get the same grid, mirrored.
 *  - The picture area has one height per screen and step (tiles.css `--pic`): it grows with the step by the same
 *    factor as the text (`PICTURE_STEP`), so a larger setting never shrinks a picture.
 *  - A short last row STRETCHES over the full width (owner decision 2026-12-26, superseding RB-68 round 11's
 *    start-aligned short row: "3+1, and the lower part spans the 3 items with the same length instead of a lower
 *    width, in the Glisse design language"): its cards share the row equally (3 columns + 1 card: one card the
 *    grid's width; + 2: two cards of 1.5 columns each), so every row is as wide as the grid, symmetric, with no
 *    gap; the card height stays one, the picture and the name centred in a wide card (`gridUnits`, `spanOf`).
 *  - ONE card height per screen and size step, on every question and in both scripts (RB-68 round 13): the names
 *    keep two lines' room at the Arabic size, and the card is the tallest that shows four answers (`sizedRows`: one
 *    row of four in landscape, two rows in portrait) in the room a question of the reference height leaves
 *    (`cardCap`), its picture area never taller than wide; where that is less than the designed card, the pictures
 *    give way (`pictureShare`). A question longer than the reference with four answers or fewer still shows them all
 *    (the pictures give way further, `pictureFloor`). Past that the box shows WHOLE rows only (never half a card)
 *    and a labelled bar under it says there are more ("Diğer seçenekler").
 */

/** The picture area's height per size step, times the screen's base (tiles.css `--pz`): the text's factor, 1 / 1.15 / 1.3. */
export const PICTURE_STEP = [1, 1.15, 1.3] as const;

/** The narrowest card on the landscape kiosk, in rem (at every size step). */
export const LANDSCAPE_CARD_REM = 11;

/** A portrait grid at least this many root ems wide (times the text step) takes three columns: the tablet and the
 * portrait kiosk at the designed size; a phone, and a larger step, two (so a name keeps to two lines). */
export const PORTRAIT_THREE_REM = 26;

/**
 * Columns for a grid `gridW` CSS pixels wide. Portrait: two on a phone, three on a tablet and the portrait kiosk
 * at the designed size (a grid of `PORTRAIT_THREE_REM` times the text step or more), so five answers fit there. Landscape: four
 * where four cards of `LANDSCAPE_CARD_REM` fit side by side (the kiosk's column beside her), else three. Never more at a larger step.
 */
export function columnsFor(landscape: boolean, gridW: number, rem: number, tz: number): number {
  if (!landscape) return gridW >= PORTRAIT_THREE_REM * rem * Math.max(1, tz) ? 3 : 2;
  // four answers side by side at every step where four cards of the designed width fit (the names keep two lines
  // by their own smaller size, --lbs), so a short question never needs a second row beside her
  const fit = Math.floor(gridW / (LANDSCAPE_CARD_REM * rem));
  return Math.max(3, Math.min(4, fit));
}

/** Empty places at the end of the last row (before it stretches, `spanOf`). */
export const holes = (n: number, cols: number): number => (cols - (n % cols)) % cols;

const gcd = (a: number, b: number): number => (b === 0 ? a : gcd(b, a % b));
/**
 * The grid's fine units (owner decision 2026-12-26): the least common multiple of 1..cols, so a full row of `cols`
 * cards and a short last row of any 1..cols-1 cards both divide it evenly (2 → 2, 3 → 6, 4 → 12).
 */
export function gridUnits(cols: number): number {
  let u = 1;
  for (let k = 2; k <= Math.max(1, Math.floor(cols)); k++) u = (u * k) / gcd(u, k);
  return u;
}
/** How many of the grid's units card `n` (0-based) of `count` spans: a full row's share, or the short last row's. */
export function spanOf(n: number, count: number, cols: number): number {
  const c = Math.max(1, Math.floor(cols));
  const u = gridUnits(c);
  const short = count % c;
  return short && n >= count - short ? u / short : u / c;
}

/**
 * How far the picture area may shrink below the screen's card (a share of its height, `--pf` in tiles.css), only
 * for a question longer than the reference: four answers or fewer always show them all (the pictures give way);
 * a longer one keeps the screen's card and shows whole rows with the labelled bar.
 */
export const pictureFloor = (n: number): number => (n <= 4 ? 0.35 : 1);

/** Rows every screen's card is sized to show at once: four answers on any grid (one row of four in landscape,
 * two rows of two or three in portrait). */
export const sizedRows = (cols: number): number => Math.ceil(4 / Math.max(1, cols));

/**
 * The tallest card of a screen and size step: `rows` rows (with their gaps) in the reference room, the room a
 * question of the reference height leaves (useStageLayout.ts `--opt-ref`), less `reserve` (the "Diğer seçenekler"
 * bar where one row is all the screen shows). It does not depend on the question, so every question of the screen
 * and step gets the same card.
 */
export const cardCap = (refRoom: number, gap: number, rows = 2, reserve = 0): number => Math.max(0, (refRoom - reserve - (rows - 1) * gap) / Math.max(1, rows));

/** The text's factor per size step (stage.css --tz). */
export const STEP_TZ = [1, 1.15, 1.3] as const;

/**
 * The picture area per size step, never smaller at a larger step (the owner: the patient makes the pictures AND the
 * text bigger). `fit[t]` is what step t gives with her figure as designed, `most[t]` with her figure at its smallest
 * (she gives way first, only at a larger step). Each step takes the most it can that every larger step can still
 * match: the normal step keeps her figure, a larger one asks her to give way only for what it needs.
 */
export function stepWells(fit: readonly number[], most: readonly number[]): number[] {
  const out: number[] = [];
  for (let t = 0; t < fit.length; t += 1) {
    const ahead = Math.min(...most.slice(t + 1), Infinity);
    const own = t === 0 ? fit[0]! : Math.max(out[t - 1]!, fit[t]!);
    out.push(Math.min(own, ahead, t === 0 ? Infinity : most[t]!));
  }
  return out;
}

/**
 * The picture area's share (`--pf`) that brings a card of natural height `card` (its picture area `well` tall at
 * share 1) down to `cap`, never under `floor` nor a well of `minWell`; 1 when it already fits. Rounded down to
 * 1/200, so equal inputs give one size.
 */
export function pictureShare(card: number, well: number, cap: number, floor = 0, minWell = 0): number {
  if (card <= cap || well <= 0) return 1;
  const v = (cap - (card - well)) / well;
  const least = Math.max(floor, minWell / well);
  return Math.max(Math.min(1, least), Math.min(1, Math.floor(v * 200) / 200));
}

/** Whole rows that fit in `room` CSS pixels (cards `card` tall, `gap` between rows), never fewer than one. */
export function wholeRows(room: number, card: number, gap: number): number {
  if (card <= 0) return 1;
  return Math.max(1, Math.floor((room + gap) / (card + gap)));
}

/** The height of a box that shows `rows` whole rows, its own padding `pad` included. */
export const rowsBox = (rows: number, card: number, gap: number, pad: number): number => Math.round(pad + rows * card + Math.max(0, rows - 1) * gap);

/** The optical size every object is brought to: its drawn area as a share of the picture area's height squared. */
const AREA = 0.62;
/** Room left around an object inside the picture area (width, height). */
const FIT_W = 0.92;
const FIT_H = 0.92;
/** A small object is never blown up more than this. */
const MAX_UP = 1.5;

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
