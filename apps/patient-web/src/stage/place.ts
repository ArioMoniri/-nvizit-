/**
 * Where a character stands, as a pure function of what is measured on the screen: the viewport, the
 * header, the union outline of whatever covers the character now (a tray, the patient's tile, a sheet,
 * the keyboard, an answer control of any height) and the character's own proportions from the clip
 * manifest. Nothing here is fixed per screen or per clip (owner decisions 77, 78).
 *
 * When the cover would hide most of the character it is moved and scaled so that it peeks over the
 * cover's top edge: down to the hands when there is room, else the shoulders, the chin, or just the eyes.
 * With no room above, it peeks from beside the cover; with no room there either, a small head goes to
 * the nearest free corner. Distances are CSS pixels; `x` is the centre of the character's square in
 * physical (left-to-right) coordinates.
 */

/** Landmarks of a figure inside its square clip, as fractions of the size from the top (`half`: half its head's width). */
export interface Anchors {
  head: number;
  eyes: number;
  chin: number;
  shoulders: number;
  hands: number;
  half: number;
}

export interface Box {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

export interface Spot {
  /** Centre of the square, physical x. */
  x: number;
  /** Top of the square. */
  y: number;
  size: number;
}

/** `under`: lowered to hang under the words above it; `above` / `side` / `corner`: peeking past a cover. */
export type PeekMode = "rest" | "under" | "above" | "side" | "corner";
export interface Placement extends Spot {
  mode: PeekMode;
}

export interface PlaceInput {
  rest: Spot;
  anchors: Anchors;
  viewport: { width: number; height: number };
  /** The lowest line the hair may reach: the header's bottom, or the bottom of the words above the character. */
  ceiling: number;
  /** The union outline of what lies over the character, or null when nothing does. */
  cover: Box | null;
}

/** A character is never drawn smaller than this (CSS pixels). */
export const MIN_SIZE = 96;
/** Clear space between the face and an edge it must not touch. */
export const MARGIN = 6;

const round = (p: Spot, mode: PeekMode): Placement => ({ x: Math.round(p.x), y: Math.round(p.y), size: Math.round(p.size), mode });
const hit = (a: Box, b: Box) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

/** The face (hair to chin) as a box, for the rule that nothing lies over it. */
export function faceBox(p: Spot, a: Anchors): Box {
  return { left: p.x - a.half * p.size, right: p.x + a.half * p.size, top: p.y + a.head * p.size, bottom: p.y + a.chin * p.size };
}

/** The column a body takes at rest: a cover or a caption concerns the character only if it crosses this. */
export function crossesHer(rest: Spot, left: number, right: number): boolean {
  const half = 0.24 * rest.size;
  return left < rest.x + half && right > rest.x - half;
}

export function placeMascot({ rest, anchors: a, viewport, ceiling, cover }: PlaceInput): Placement {
  const W = viewport.width;
  const H = viewport.height;
  const over = cover && crossesHer(rest, cover.left, cover.right) ? cover : null;
  // Nothing covers the character, or only what is below the shoulders: it stands where the layout puts it,
  // unless the words above reach down to its hair: then it hangs just under them, smaller if it must.
  if (!over || over.top >= rest.y + a.shoulders * rest.size) {
    if (rest.y + a.head * rest.size >= ceiling) return round(rest, "rest");
    const edge = over ? over.top - MARGIN : H;
    const size = Math.max(MIN_SIZE, Math.min(rest.size, (edge - ceiling) / (a.shoulders - a.head)));
    return round({ x: rest.x, y: ceiling - a.head * size, size }, "under");
  }
  cover = over;

  // 1. Above the cover: the deepest band (hands, shoulders, chin, eyes) that still leaves a real figure.
  const band = cover.top - MARGIN - ceiling;
  const eyesBand = a.eyes + 0.08;
  const tries: [number, number][] = [
    [a.hands, 0.7 * rest.size],
    [a.shoulders, 1.5 * MIN_SIZE],
    [a.chin, MIN_SIZE],
    [eyesBand, MIN_SIZE],
  ];
  for (const [anchor, least] of tries) {
    const size = Math.min(rest.size, band / (anchor - a.head));
    if (size < least) continue;
    const x = Math.min(Math.max(rest.x, a.half * size + MARGIN), W - a.half * size - MARGIN);
    return round({ x, y: cover.top - MARGIN - anchor * size, size }, "above");
  }

  // 2. Beside the cover: the head, whole, in the wider free strip, level with the cover's top.
  const faceW = (size: number) => 2 * a.half * size;
  const faceH = (size: number) => (a.chin - a.head) * size;
  const strips = [
    { from: MARGIN, to: cover.left - MARGIN },
    { from: cover.right + MARGIN, to: W - MARGIN },
  ].sort((p, q) => q.to - q.from - (p.to - p.from));
  const room = H - MARGIN - ceiling;
  for (const s of strips) {
    const size = Math.min(rest.size, (s.to - s.from) / (2 * a.half), room / (a.chin - a.head));
    if (size < MIN_SIZE) continue;
    const x = (s.from + s.to) / 2;
    const top = Math.min(Math.max(ceiling, cover.top - faceH(size) / 2), H - MARGIN - faceH(size));
    return round({ x, y: top - a.head * size, size }, "side");
  }

  // 3. A small head in the nearest free corner.
  const size = MIN_SIZE;
  const xs = [MARGIN + faceW(size) / 2, W - MARGIN - faceW(size) / 2];
  const ys = [ceiling - a.head * size, H - MARGIN - a.chin * size];
  const corners = xs.flatMap((x) => ys.map((y) => ({ x, y, size })));
  const free = corners.filter((c) => !hit(faceBox(c, a), cover));
  const pick = (free.length ? free : corners).sort((p, q) => Math.hypot(p.x - rest.x, p.y - rest.y) - Math.hypot(q.x - rest.x, q.y - rest.y))[0]!;
  return round(pick, "corner");
}

/**
 * How tall the words may be (they scroll inside this): down to the nearest thing under them, and, when
 * the character stands under the words, leaving its head and shoulders room above the cover.
 */
export function captionRoom(top: number, below: number, under: Anchors | null, floor = 56): number {
  const reserve = under ? 1.6 * MIN_SIZE * (under.shoulders - under.head) + 2 * MARGIN : 0;
  return Math.max(floor, Math.round(below - top - reserve - 8));
}
