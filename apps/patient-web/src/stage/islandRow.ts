// The top row's free gap and the island's form in it (owner, v1.0.1, option A; the smallest check, option (c),
// agreed by C-MED). Pure, shared by the island (stage/Notch.tsx), its unit test and the booth's e2e sweep, so the
// sweep checks the very choice the booth makes.

/** A box across the top row, px from the screen's left. */
export interface Span {
  l: number;
  r: number;
}

/** v1.0.1 (owner, option A): px the island keeps clear of every control in the top row and the Vivax mark. */
export const ROW_CLEAR = 8;

/**
 * The top row's free gap (owner, v1.0.1, option A "centre it in the free gap"): the widest stretch between two of
 * the row's boxes (the journey, the round buttons, the report flag, the Vivax mark), less ROW_CLEAR px each side.
 * Measured as laid out, so a right-to-left row (mirrored) and a long section name are taken as they are. Null
 * when no gap lies between two boxes. Pure, for the unit test.
 */
export function rowGap(boxes: readonly Span[], clear = ROW_CLEAR): Span | null {
  const iv = boxes.filter((b) => b.r > b.l).map((b) => [b.l, b.r] as const).sort((a, b) => a[0] - b[0]);
  let best: Span | null = null;
  let at = iv.length ? iv[0]![1] : 0;
  for (const [l, r] of iv.slice(1)) {
    if (l - at > (best ? best.r - best.l : 0)) best = { l: at, r: l };
    at = Math.max(at, r);
  }
  if (!best || best.r - best.l <= 2 * clear) return null;
  return { l: best.l + clear, r: best.r - clear };
}

/** The smallest check (owner's pick (c)): 26 px, 4 px clear of its neighbours (C-MED), in px whatever the text size. */
export const TIGHT_PX = 26;
export const TIGHT_CLEAR = 4;

/** The full line fits the gap (the open pill's width `linePx` against the gap's width), as the island decides it. */
export const fitsLine = (gapPx: number, linePx: number) => linePx <= gapPx + 0.5;

/** The island's form in the row: its full line, the round check, the smallest check. */
export type RowForm = "full" | "check" | "small";

/**
 * Where the island stands in the row, and in what form (owner, option A: "the full line where it fits, else the
 * check"): the widest gap with ROW_CLEAR px either side; the full line there when its open pill (`linePx` wide)
 * fits, else the round check (`roundPx` wide) when that fits; else, only then, the smallest check with TIGHT_CLEAR px
 * (`tight`, owner's pick (c)); else null (the lane under the row, a safety net only: C-MED's sweep pins that no
 * section name reaches it). Without `linePx` the full line is not weighed (the form is the check's).
 */
export function chooseRow(boxes: readonly Span[], roundPx: number, linePx?: number): { gap: Span; tight: boolean; form: RowForm } | null {
  const g = rowGap(boxes);
  if (g && linePx !== undefined && fitsLine(g.r - g.l, linePx)) return { gap: g, tight: false, form: "full" };
  if (g && g.r - g.l >= roundPx) return { gap: g, tight: false, form: "check" };
  const t = rowGap(boxes, TIGHT_CLEAR);
  if (t && t.r - t.l >= TIGHT_PX - 0.5) return { gap: t, tight: true, form: "small" };
  return null;
}
