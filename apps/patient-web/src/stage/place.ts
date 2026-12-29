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
 *
 * Buttons, fields, the answer tray, the patient's tile and the way out never lie over the character at all
 * (owner decision 116, RB-49): they are a region of their own, and the character stands whole above them
 * (or beside them), as large as the room between her words and them allows. Only a sheet (history,
 * summary) still covers her; she peeks over that.
 */

/** Landmarks of a figure inside its square clip, as fractions of the size from the top (`half`: half its head's width). */
export interface Anchors {
  head: number;
  eyes: number;
  chin: number;
  shoulders: number;
  hands: number;
  half: number;
  /** Half the width of the torso at its widest (her figure below the chin); absent: 1.7 times the head's. */
  body?: number;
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

/**
 * `under`: lowered to hang under the words above it; `above` / `side` / `corner`: peeking past a cover;
 * `clear`: moved and scaled, whole, out of the controls' way.
 */
/** `gone`: no room for her whole smallest figure without her standing over the words (stage/useStageLayout.ts). */
export type PeekMode = "rest" | "under" | "above" | "side" | "corner" | "clear" | "gone";
export interface Placement extends Spot {
  mode: PeekMode;
}

export interface PlaceInput {
  rest: Spot;
  anchors: Anchors;
  viewport: { width: number; height: number };
  /** The lowest line the hair may reach: the header's bottom, or the bottom of the words above the character. */
  ceiling: number;
  /** The union outline of what lies over the character, or null when nothing does (a sheet: she peeks over it). */
  cover: Box | null;
  /** The union outline of the controls in her column (tray, tile, way out): she stands whole clear of it. */
  controls?: Box | null;
}

/** A character is never drawn smaller than this (CSS pixels). */
export const MIN_SIZE = 96;
/** Clear space between the face and an edge it must not touch. */
export const MARGIN = 6;
/** Where her figure ends in the square (the clip fades out below this). */
export const FOOT = 0.97;

/** Half the width of her torso, as a fraction of the size. */
export const bodyHalf = (a: Anchors): number => a.body ?? 1.7 * a.half;

const round = (p: Spot, mode: PeekMode): Placement => ({ x: Math.round(p.x), y: Math.round(p.y), size: Math.round(p.size), mode });
const hit = (a: Box, b: Box) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;

/** The face (hair to chin) as a box, for the rule that nothing lies over it. */
export function faceBox(p: Spot, a: Anchors): Box {
  return { left: p.x - a.half * p.size, right: p.x + a.half * p.size, top: p.y + a.head * p.size, bottom: p.y + a.chin * p.size };
}

/** Her whole figure as two boxes: the head (hair to chin) and the torso (chin to where the clip fades out). */
export function figureBoxes(p: Spot, a: Anchors): [Box, Box] {
  const b = bodyHalf(a) * p.size;
  return [faceBox(p, a), { left: p.x - b, right: p.x + b, top: p.y + a.chin * p.size, bottom: p.y + FOOT * p.size }];
}

/** The column her torso takes: a control concerns the character only if it crosses this. */
export function crossesBody(rest: Spot, a: Anchors, left: number, right: number): boolean {
  const half = bodyHalf(a) * rest.size;
  return left < rest.x + half && right > rest.x - half;
}

/** The column a body takes at rest: a cover or a caption concerns the character only if it crosses this. */
export function crossesHer(rest: Spot, left: number, right: number): boolean {
  const half = 0.24 * rest.size;
  return left < rest.x + half && right > rest.x - half;
}

export function placeMascot({ rest, anchors: a, viewport, ceiling, cover, controls }: PlaceInput): Placement {
  const W = viewport.width;
  const H = viewport.height;
  if (controls && crossesBody(rest, a, controls.left, controls.right)) return standClear(rest, a, viewport, ceiling, controls);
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
 * The controls are in her column: she stands whole above them, her figure ending a margin over their top
 * edge, as large as the room between the ceiling and that edge allows (never larger than at rest). With
 * too little room above she stands whole beside them; with none there either, at the smallest size on
 * their edge (her words scroll to leave her that room, see captionRoom).
 */
function standClear(rest: Spot, a: Anchors, viewport: { width: number; height: number }, ceiling: number, controls: Box): Placement {
  const W = viewport.width;
  const H = viewport.height;
  const floor = Math.min(controls.top, H) - MARGIN;
  const tall = FOOT - a.head;
  const b = bodyHalf(a);
  // Nothing is cut at the sides when the screen is wide enough for her torso.
  const inside = (x: number, size: number) => (2 * b * size + 2 * MARGIN > W ? W / 2 : Math.min(Math.max(x, b * size + MARGIN), W - b * size - MARGIN));
  if (rest.y + a.head * rest.size >= ceiling - 1 && rest.y + FOOT * rest.size <= floor + 1) return round(rest, "rest");

  // 1. Above the controls, whole.
  const size = Math.min(rest.size, (floor - ceiling) / tall);
  if (size >= MIN_SIZE) return round({ x: inside(rest.x, size), y: floor - FOOT * size, size }, "clear");

  // 2. Beside them, whole, in the wider free strip.
  const strips = [
    { from: MARGIN, to: controls.left - MARGIN },
    { from: controls.right + MARGIN, to: W - MARGIN },
  ].sort((p, q) => q.to - q.from - (p.to - p.from));
  for (const s of strips) {
    const side = Math.min(rest.size, (s.to - s.from) / (2 * b), (H - MARGIN - ceiling) / tall);
    if (side < MIN_SIZE) continue;
    return round({ x: (s.from + s.to) / 2, y: Math.max(ceiling - a.head * side, Math.min(H - MARGIN, controls.bottom) - FOOT * side), size: side }, "clear");
  }

  // 3. The smallest figure on their edge.
  return round({ x: inside(rest.x, MIN_SIZE), y: floor - FOOT * MIN_SIZE, size: MIN_SIZE }, "clear");
}

/**
 * How tall the words may be (they scroll inside this): down to the nearest thing under them, and, when
 * the character stands under the words, leaving its head and shoulders room above the cover.
 */
/** The height of her smallest whole figure, with its margins (she never stands behind a control). */
export const figureReserve = (a: Anchors): number => Math.max(1.6 * MIN_SIZE * (a.shoulders - a.head), MIN_SIZE * (FOOT - a.head)) + 2 * MARGIN;

export function captionRoom(top: number, below: number, under: Anchors | null, floor = 56): number {
  // Room for her smallest whole figure (she never stands behind a control).
  const reserve = under ? figureReserve(under) : 0;
  return Math.max(floor, Math.round(below - top - reserve - 8));
}

/**
 * The words come first: on a short screen the words would be squeezed under her smallest figure (her words
 * scroll inside `captionRoom`) or her smallest figure would stand over them. Then she leaves the screen and
 * the words take the room: true when her figure, as placed, reaches above `ceiling` (the words' end), or when
 * the words need more than `room` and less of them would be hidden without her (`bare`). `gone`: she has already
 * left for her words in this turn and viewport, and comes back only with `RETURN_MARGIN` to spare.
 */
export function wordsFirst(p: Placement, a: Anchors, ceiling: number, need: number, room: number, bare: number, gone = false): boolean {
  if (wordsSqueezed(need, room, bare, gone)) return true;
  return p.mode === "clear" && p.y + a.head * p.size < ceiling - 1 + (gone ? RETURN_MARGIN : 0);
}

/**
 * Once she has left for her words, she comes back only with this much room to spare (a hysteresis): a measure
 * near the edge (her words a few pixels over or under) never sends her out and back in at rest (bundle12, the
 * kiosk's story screen, C-PAPER's probe: 11 leaves and returns in 3 s). A new question, turn or viewport
 * decides afresh (stage/useStageLayout.ts).
 */
export const RETURN_MARGIN = 24;

/**
 * Her words squeezed under her smallest figure (they need more than `room`, and less of them is hidden without her,
 * `bare`): she leaves and the words take the room. `gone`: she has already left for them, so she stays out until they
 * fit with `RETURN_MARGIN` to spare.
 */
/** Where and when she left for her words (stage/useStageLayout.ts): the viewport and the screen's key. */
export type LeftFor = { W: number; H: number; key: string };

/**
 * Still gone for her words: she left (peek "gone") in this same viewport and on this same screen. A new question or
 * turn (another key) or another viewport decides afresh, with no margin held over from the screen before.
 */
export const stillGone = (peek: string | undefined, left: LeftFor | null, W: number, H: number, key: string): boolean =>
  peek === "gone" && !!left && left.W === W && left.H === H && left.key === key;

export const wordsSqueezed = (need: number, room: number, bare: number, gone = false): boolean =>
  bare > room + 1 && need > room + (gone ? -RETURN_MARGIN : 1);

/** Her still layout box (useStageLayout.ts, the no-shift glide): where, how large, and in which layout it was laid out. */
export type StillBox = { left: number; top: number; size: number; W: number; H: number; kb: boolean };

/** Her rest below this share of the still box lays the box out again (see `stillBox`). */
export const STILL_SHRINK = 0.75;

/**
 * Her still layout box for this pass (bundle12, no layout shift as she moves): laid out at the largest rest she takes
 * in this layout, so each glide is a translate and a scale of at most 1 from it. It is laid out again in another
 * viewport, at a larger rest, when the typing layout (data-kb) starts or ends, and when her rest falls well below it
 * (STILL_SHRINK): kept at the full-height rest of the screen's first frame, it was 2.6 times her size on the landscape
 * typing screen (936 px for 362 px at 1440x900), a box drawn and scaled every frame that halved the frame rate there
 * (C-VIVA entry trace 52444730612: 45 ms frames against 18 ms), and the typing fit read a moving layout as still.
 */
export function stillBox(b0: StillBox | null, rest: { left: number; top: number; size: number }, W: number, H: number, kb: boolean): StillBox {
  if (!b0 || b0.W !== W || b0.H !== H || b0.kb !== kb || rest.size > b0.size + 0.5 || rest.size < STILL_SHRINK * b0.size) return { left: rest.left, top: rest.top, size: rest.size, W, H, kb };
  return b0;
}
