/**
 * RB-59: the body map's views. Every view is a camera crop (`crop`, a viewBox) of ONE drawing: the accurate
 * open-source body and head outlines vendored from react-body-map (MIT, ./vendor), in its 724-unit frame (the
 * back view 720 units to the right). Zooming in is moving the camera from the whole figure to a detail crop,
 * so the regions and the outline always line up.
 *
 * Each region (codes of content/overlays/localisation_tr.yaml; owner decision 122: the nine abdominal regions
 * on the torso, the head's regions on the head) has an invisible hit area (`x`, `y`, `w`, `h`) and the
 * area drawn for it inside the outline (`vis`, clipped to the outline; dashed boundary, solid fill when
 * chosen). A unit test keeps every hit area at least 48 px at the smallest drawn width (`minWidth`) and the
 * codes equal to the overlay's.
 *
 * The figure faces the patient in the front views: the patient's right is on the viewer's left; in the back
 * views the other way round. A right-to-left page never mirrors the figure.
 */
import { HEAD_BACK, HEAD_FRONT, OUTLINE_BACK, OUTLINE_FRONT } from "./vendor/reactBodyMap";

export type ViewName = "front" | "back" | "head" | "abdomen" | "arm" | "leg" | "hand" | "foot";
/** Which face of a view: the figure from the front or from the back (palm or back of the hand, top or sole). */
export type Face = "front" | "back";
/** The views drawn ("back" is the whole figure's back face). */
export type DrawnView = Exclude<ViewName, "back">;
export type Side = "sag" | "sol";

export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** A region (or a zoom target that opens another view): its hit area, and the area drawn for it. */
export interface Block extends Rect {
  code?: string;
  zoom?: { view: DrawnView; side?: Side };
  vis?: Rect;
}

export interface Shot {
  /** The camera: the part of the drawing this view shows (a viewBox). */
  crop: Rect;
  /** The outline drawn (and clipping the regions): the body outline and the head outlines. */
  outline: readonly string[];
  blocks: readonly Block[];
  /** Where the patient's right side is drawn. */
  right: "left" | "right";
}

export interface ViewSpec {
  /** Smallest drawn width in CSS px (the stylesheet keeps the figure at least this wide). */
  minWidth: number;
  /** Per face, and per side for a one-sided view (an arm, a hand, a leg, a foot). */
  shots: Partial<Record<Face, Partial<Record<Side | "both", Shot>>>>;
}

const r = (x: number, y: number, w: number, h: number): Rect => ({ x, y, w, h });
const FRONT = [OUTLINE_FRONT, ...HEAD_FRONT.slice(1), HEAD_FRONT[0]!];
const BACK = [OUTLINE_BACK, ...HEAD_BACK.slice(1), HEAD_BACK[0]!];
/** The middle of the figure, front and back (for the patient's left side, mirrored from the right). */
const MID = { front: 364, back: 1084 };
const mirrorRect = (q: Rect, mid: number): Rect => r(2 * mid - q.x - q.w, q.y, q.w, q.h);
const mirrorBlock = (b: Block, mid: number, from: Side, to: Side): Block => ({
  ...b,
  ...mirrorRect(b, mid),
  ...(b.vis ? { vis: mirrorRect(b.vis, mid) } : {}),
  ...(b.code ? { code: b.code.replace(new RegExp(`_${from}$`), `_${to}`) } : {}),
  ...(b.zoom?.side ? { zoom: { ...b.zoom, side: to } } : {}),
});
/** A one-sided shot of the right side and its mirror for the left one. */
function sided(right: Shot, mid: number): Record<Side, Shot> {
  return {
    sag: right,
    sol: { ...right, crop: mirrorRect(right.crop, mid), blocks: right.blocks.map((b) => mirrorBlock(b, mid, "sag", "sol")), right: right.right },
  };
}
/** The same shot moved to the back drawing (720 units to the right). */
const toBack = (q: Rect): Rect => r(q.x + 720, q.y, q.w, q.h);

// ── the whole figure ──────────────────────────────────────────────────────────────────────────────────
const WHOLE_CROP = r(60, 85, 608, 1276);
function whole(face: Face): Shot {
  const front = face === "front";
  const dx = front ? 0 : 720;
  const m = (q: Rect) => r(q.x + dx, q.y, q.w, q.h);
  // From the front the viewer's left limb is the patient's right one; from the back, the left one.
  const [onLeft, onRight]: [Side, Side] = front ? ["sag", "sol"] : ["sol", "sag"];
  const row = (codes: readonly [string, string, string], y: number, h: number, visY: number, visH: number): Block[] =>
    codes.map((code, i) => ({ ...m(r(228 + i * 90, y, 90, h)), code, vis: m(r(i === 0 ? 236 : 228 + i * 90, visY, i === 1 ? 90 : 82, visH)) }));
  const out: Block[] = [
    { ...m(r(288, 90, 152, 158)), zoom: { view: "head" }, vis: m(r(280, 85, 168, 165)) },
    { ...m(r(60, 300, 164, 520)), zoom: { view: "arm", side: onLeft }, vis: m(r(40, 280, 200, 560)) },
    { ...m(r(504, 300, 164, 520)), zoom: { view: "arm", side: onRight }, vis: m(r(488, 280, 200, 560)) },
    { ...m(r(228, 744, 134, 611)), zoom: { view: "leg", side: onLeft }, vis: m(r(220, 760, 144, 600)) },
    { ...m(r(366, 744, 134, 611)), zoom: { view: "leg", side: onRight }, vis: m(r(364, 760, 144, 600)) },
  ];
  if (front) {
    out.push(
      { ...m(r(318, 252, 90, 88)), code: "boyun_on", vis: m(r(318, 250, 90, 66)) },
      ...row(["gogus_sag", "gogus_orta", "gogus_sol"], 344, 96, 316, 124),
      { ...m(r(250, 444, 228, 196)), zoom: { view: "abdomen" }, vis: m(r(236, 440, 256, 204)) },
      ...row(["kasik_sag", "cinsel_bolge", "kasik_sol"], 644, 96, 644, 116),
    );
  } else {
    out.push(
      { ...m(r(318, 252, 90, 88)), code: "boyun_arka", vis: m(r(318, 250, 90, 66)) },
      ...row(["sirt_sol", "sirt_orta", "sirt_sag"], 344, 96, 316, 124),
      ...row(["bel_sol", "bel_orta", "bel_sag"], 444, 86, 440, 94),
      { ...m(r(228, 534, 134, 86)), code: "yan_sol", vis: m(r(228, 534, 136, 90)) },
      { ...m(r(366, 534, 134, 86)), code: "yan_sag", vis: m(r(364, 534, 136, 90)) },
      { ...m(r(228, 624, 134, 116)), code: "kalca_sol", vis: m(r(228, 624, 136, 136)) },
      { ...m(r(366, 624, 134, 116)), code: "kalca_sag", vis: m(r(364, 624, 136, 136)) },
    );
  }
  return { crop: m(WHOLE_CROP), outline: front ? FRONT : BACK, blocks: out, right: front ? "left" : "right" };
}

// ── the head: a layout in a 320-unit frame placed on the head outline's crop ───────────────────────────
const HEAD_CROP = r(270, 88, 190, 214);
function head(face: Face): Shot {
  const crop = face === "front" ? HEAD_CROP : toBack(HEAD_CROP);
  const s = crop.w / 320;
  const f = (x: number, y: number, w: number, h: number): Rect => r(crop.x + x * s, crop.y + y * s, w * s, h * s);
  const pair = (base: string, a: Block, b: Block): Block[] => {
    const [left, right]: [Side, Side] = face === "front" ? ["sag", "sol"] : ["sol", "sag"];
    return [
      { ...a, code: `${base}_${left}` },
      { ...b, code: `${base}_${right}` },
    ];
  };
  const blocks: Block[] =
    face === "front"
      ? [
          { ...f(80, 4, 160, 56), code: "bas_tepe", vis: f(40, 0, 240, 62) },
          ...pair("bas_yan", f(26, 64, 60, 56), f(234, 64, 60, 56)),
          { ...f(90, 64, 140, 54), code: "bas_alin", vis: f(86, 62, 148, 56) },
          ...pair("bas_sakak", f(56, 122, 52, 54), f(212, 122, 52, 54)),
          ...pair("goz", f(110, 122, 50, 54), f(160, 122, 50, 54)),
          ...pair("kulak", { ...f(0, 124, 54, 74), vis: f(26, 118, 36, 86) }, { ...f(266, 124, 54, 74), vis: f(258, 118, 36, 86) }),
          ...pair("yanak", f(56, 178, 52, 54), f(212, 178, 52, 54)),
          { ...f(112, 178, 96, 54), code: "burun" },
          ...pair("cene", f(60, 234, 52, 54), f(208, 234, 52, 54)),
          { ...f(116, 234, 88, 54), code: "agiz" },
          ...pair("boyun_yan", f(96, 292, 60, 60), f(164, 292, 60, 60)),
        ]
      : [
          { ...f(80, 4, 160, 56), code: "bas_tepe", vis: f(40, 0, 240, 62) },
          ...pair("bas_yan", f(26, 64, 60, 106), f(234, 64, 60, 106)),
          { ...f(90, 64, 140, 168), code: "bas_ense" },
          ...pair("kulak", { ...f(0, 174, 54, 74), vis: f(26, 118, 36, 86) }, { ...f(266, 174, 54, 74), vis: f(258, 118, 36, 86) }),
          { ...f(100, 292, 120, 60), code: "boyun_arka" },
        ];
  return { crop, outline: face === "front" ? FRONT : BACK, blocks, right: face === "front" ? "left" : "right" };
}

// ── the abdomen: the nine regions on the torso (the four quadrants follow from them) and the groin ─────
function abdomen(): Shot {
  const cols = [
    [240, 76],
    [316, 96],
    [412, 76],
  ] as const;
  const rows = [
    [420, 95],
    [515, 95],
    [610, 90],
  ] as const;
  const grid = [
    ["karin_ust_sag", "karin_mide_ustu", "karin_ust_sol"],
    ["karin_yan_sag", "karin_gobek", "karin_yan_sol"],
    ["karin_alt_sag", "karin_kasik_ortasi", "karin_alt_sol"],
  ];
  const blocks: Block[] = grid.flatMap((codes, i) =>
    codes.map((code, j) => {
      const [x, w] = cols[j]!;
      const [y, h] = rows[i]!;
      return { ...r(x, y, w, h), code, vis: r(j === 0 ? 200 : x, i === 0 ? 395 : y, j === 1 ? w : w + 40, i === 0 ? h + 25 : h) };
    }),
  );
  blocks.push({ ...r(240, 700, 124, 70), code: "kasik_sag", vis: r(200, 700, 164, 80) }, { ...r(364, 700, 124, 70), code: "kasik_sol", vis: r(364, 700, 164, 80) });
  return { crop: r(228, 400, 272, 380), outline: FRONT, blocks, right: "left" };
}

// ── an arm, a leg, a hand, a foot (the right side; the left one is its mirror) ─────────────────────────
const ARM: Shot = {
  crop: r(40, 285, 270, 545),
  outline: FRONT,
  right: "left",
  blocks: [
    ["omuz", 190, 300],
    ["kol_ust", 170, 386],
    ["dirsek", 150, 472],
    ["onkol", 120, 558],
    ["el_bilegi", 95, 644],
    ["el", 50, 730],
  ].map(([code, x, y]) => ({ ...r(x as number, y as number, 92, 86), code: `${code}_sag`, vis: r((x as number) - 40, y as number, 172, 86) })),
};
const LEG: Shot = {
  crop: r(215, 735, 165, 625),
  outline: FRONT,
  right: "left",
  blocks: (
    [
      ["kalca", 232, 740, 128, 70],
      ["uyluk", 232, 810, 128, 130],
      ["diz", 240, 940, 118, 90],
      ["baldir", 240, 1030, 118, 170],
      ["ayak_bilegi", 250, 1200, 100, 70],
      ["ayak", 235, 1270, 120, 85],
    ] as const
  ).map(([code, x, y, w, h]) => ({ ...r(x, y, w, h), code: `${code}_sag`, vis: r(200, y, 180, h) })),
};
const HAND_FRONT: Shot = {
  crop: r(40, 668, 130, 160),
  outline: FRONT,
  right: "left",
  blocks: [
    { ...r(80, 668, 75, 26), code: "el_bilegi_sag", vis: r(40, 660, 140, 34) },
    { ...r(88, 694, 64, 56), code: "el_avuc_sag", vis: r(86, 694, 90, 58) },
    { ...r(44, 694, 42, 52), code: "basparmak_sag", vis: r(30, 694, 56, 52) },
    { ...r(58, 752, 94, 66), code: "parmaklar_sag", vis: r(30, 746, 150, 90) },
  ],
};
/** The back of the hand: the back drawing, the thumb on the other side of the picture. */
const HAND_BACK: Shot = {
  crop: toBack(mirrorRect(HAND_FRONT.crop, MID.front)),
  outline: BACK,
  right: "right",
  blocks: HAND_FRONT.blocks.map((b) => {
    const m = mirrorBlock(b, MID.front, "sag", "sag");
    return { ...m, ...toBack(m), vis: toBack(m.vis!), code: b.code === "el_avuc_sag" ? "el_ustu_sag" : b.code };
  }),
};
const FOOT_FRONT: Shot = {
  crop: r(225, 1200, 110, 160),
  outline: FRONT,
  right: "left",
  blocks: [
    { ...r(255, 1205, 65, 52), code: "ayak_bilegi_sag", vis: r(225, 1200, 110, 57) },
    { ...r(240, 1258, 78, 42), code: "ayak_ustu_sag", vis: r(225, 1257, 110, 43) },
    { ...r(236, 1300, 80, 50), code: "ayak_parmak_sag", vis: r(225, 1300, 110, 60) },
  ],
};
const FOOT_BACK: Shot = {
  crop: toBack(mirrorRect(FOOT_FRONT.crop, MID.front)),
  outline: BACK,
  right: "right",
  blocks: [
    { ...toBack(mirrorRect(r(250, 1262, 62, 48), MID.front)), code: "topuk_sag", vis: toBack(mirrorRect(r(225, 1240, 110, 70), MID.front)) },
    { ...toBack(mirrorRect(r(240, 1310, 80, 46), MID.front)), code: "taban_sag", vis: toBack(mirrorRect(r(225, 1310, 110, 50), MID.front)) },
  ],
};

export const VIEWS: Record<DrawnView, ViewSpec> = {
  front: { minWidth: 360, shots: { front: { both: whole("front") }, back: { both: whole("back") } } },
  head: { minWidth: 340, shots: { front: { both: head("front") }, back: { both: head("back") } } },
  abdomen: { minWidth: 300, shots: { front: { both: abdomen() } } },
  arm: { minWidth: 300, shots: { front: sided(ARM, MID.front) } },
  leg: { minWidth: 300, shots: { front: sided(LEG, MID.front) } },
  hand: { minWidth: 300, shots: { front: sided(HAND_FRONT, MID.front), back: sided(HAND_BACK, MID.back) } },
  foot: { minWidth: 300, shots: { front: sided(FOOT_FRONT, MID.front), back: sided(FOOT_BACK, MID.back) } },
};

/** The shot of a view for a face and side (a one-sided view without a side: the right one). */
export function shotOf(view: DrawnView, face: Face, side: Side | null): Shot | null {
  const byFace = VIEWS[view].shots[face];
  if (!byFace) return null;
  return byFace.both ?? byFace[side ?? "sag"] ?? null;
}

function allShots(): { view: DrawnView; shot: Shot }[] {
  return (Object.keys(VIEWS) as DrawnView[]).flatMap((view) => Object.values(VIEWS[view].shots).flatMap((bySide) => Object.values(bySide ?? {}).map((shot) => ({ view, shot: shot! }))));
}

/** Every region code the figure draws (once, whichever view and face). */
export function drawnCodes(): Set<string> {
  return new Set(allShots().flatMap(({ shot }) => shot.blocks.flatMap((b) => (b.code ? [b.code] : []))));
}

/** The views that draw `code`. */
export function viewsOf(code: string): DrawnView[] {
  return [...new Set(allShots().filter(({ shot }) => shot.blocks.some((b) => b.code === code)).map(({ view }) => view))];
}

/** Every shot with its view (for the tests). */
export const SHOTS = allShots;
