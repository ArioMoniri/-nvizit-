/**
 * The body map's drawing and region atlas (owner decision 135: the approved prototype r8, hands redrawn, with
 * the review fixes of this port: the neck's two sides drawn, the sole's outer edge part of the sole; the middle of
 * the low back, which the drawing does not cut out, is a key beside it and the middle choice of "which one?" on the
 * spine). Every outline and region curve is original art drawn for Önvizit (no third-party art).
 *
 * - ONE figure per face (front, back), drawn at body scale; the head, each hand and the child's proportions are
 *   frames (affine maps) placed into it, so zooming in is a camera move over the same outline. The four foot views
 *   and the two hand views are their own drawings, placed where the figure's foot and hand are.
 * - ONE region atlas per face: a tree of smooth curved cuts that tiles the plane, so it tiles the figure with shared
 *   edges and no gaps. A view only GROUPS the atlas (`inView`).
 * - Region codes are the booth's (content/overlays/localisation_tr.yaml); the finer hand and foot codes, and the two
 *   sides of the back of the head and of the neck, roll up to a booth code (`ROLLUP`, `boothOf`).
 *
 * Pure: no DOM. Coordinates are the drawing's (the body frame: centre x = 300, the feet at y ≈ 1000).
 */
import {
  MIRM,
  Scan,
  X3,
  Xn,
  Yn,
  ap,
  at,
  classify,
  closeHalf,
  curve,
  leaf,
  mir,
  mnode,
  mul,
  outlineSamples,
  rad,
  reaches,
  smoothPath,
  ssf,
  sym,
  type Frame,
  type Leaf,
  type Mat,
  type Node,
  type Pt,
  type XY,
} from "./geom";

export type Face = "front" | "back" | "ftop" | "fsole" | "fmed" | "flat" | "hpalm" | "hback";
export const BODYF: readonly Face[] = ["front", "back"];
export const FOOTF: readonly Face[] = ["ftop", "fsole", "fmed", "flat"];
export const HANDF: readonly Face[] = ["hpalm", "hback"];
export const FACES: readonly Face[] = [...BODYF, ...FOOTF, ...HANDF];
export const isFootF = (f: Face) => FOOTF.includes(f);
export const isHandF = (f: Face) => HANDF.includes(f);
export const isDetF = (f: Face) => isFootF(f) || isHandF(f);
export const isBack = (f: Face) => f === "back" || f === "hback" || f === "fsole";

/** The views: the whole figure and the details it zooms into. */
export const DETAILS = ["head", "chest", "abd", "arm_sag", "arm_sol", "hand_sag", "hand_sol", "leg_sag", "leg_sol", "foot_sag", "foot_sol"] as const;
export type ViewKey = "whole" | (typeof DETAILS)[number];
/** The part a tap on the whole figure zooms into. */
export const ZOOM: Readonly<Record<string, ViewKey>> = {
  bas: "head",
  gogus_g: "chest",
  sirt_g: "chest",
  karin_g: "abd",
  bel_g: "abd",
  kol_sag: "arm_sag",
  kol_sol: "arm_sol",
  el_sag: "hand_sag",
  el_sol: "hand_sol",
  bacak_sag: "leg_sag",
  bacak_sol: "leg_sol",
  ayak_sag: "foot_sag",
  ayak_sol: "foot_sol",
};
export const viewsOf = (f: Face): readonly ViewKey[] => (isFootF(f) ? ["foot_sag", "foot_sol"] : isHandF(f) ? ["hand_sag", "hand_sol"] : ["whole", ...DETAILS]);

/**
 * Finer atlas codes → the booth's code (the side suffix is kept unless the booth's code is a midline one). The
 * hand: el_tenar → basparmak, el_hipotenar → el_avuc, el_parmak2–5 → parmaklar (owner decision 135); the foot
 * views' parts → ayak_bilegi / ayak_ustu / ayak_parmak / taban / topuk; the back of the head and the back of the
 * neck are cut down the midline on the drawing but are one booth region each.
 */
export const ROLLUP: Readonly<Record<string, string>> = {
  ayak_bilegi_ic: "ayak_bilegi",
  ayak_bilegi_dis: "ayak_bilegi",
  ayak_ustu_orta: "ayak_ustu",
  ayak_ustu_on: "ayak_ustu",
  ayak_parmak1: "ayak_parmak",
  ayak_parmak25: "ayak_parmak",
  taban_on: "taban",
  taban_kemer: "taban",
  taban_dis: "taban",
  ayak_dis_kenar: "ayak_ustu",
  asil: "topuk",
  el_parmak2: "parmaklar",
  el_parmak3: "parmaklar",
  el_parmak4: "parmaklar",
  el_parmak5: "parmaklar",
  el_tenar: "basparmak",
  el_hipotenar: "el_avuc",
  bas_ense: "bas_ense",
  boyun_arka: "boyun_arka",
};
const MIDLINE = new Set(["bas_ense", "boyun_arka"]);
export const baseOf = (c: string) => c.replace(/_(sag|sol)$/, "");
export const sideOf = (c: string): "sag" | "sol" | null => (/_sag$/.test(c) ? "sag" : /_sol$/.test(c) ? "sol" : null);
/** The booth code an atlas code records as. */
export function boothOf(code: string): string {
  const b = baseOf(code);
  const s = sideOf(code);
  const up = ROLLUP[b];
  if (!up) return code;
  return MIDLINE.has(up) || !s ? up : `${up}_${s}`;
}

/** The view a code belongs to: its own code, an area that zooms ("g:…", the whole figure), or null. */
export function inView(K: ViewKey, code: string, group: string): string | null {
  if (K === "whole") return "g:" + group;
  if (K === "head") return group === "bas" ? code : null;
  if (K === "chest") return group === "gogus_g" || group === "sirt_g" || /^omuz_/.test(code) ? code : null;
  if (K === "abd") return group === "karin_g" || group === "bel_g" ? code : null;
  const [v, s] = K.split("_");
  if (v === "arm") return group === "kol_" + s ? code : null;
  if (v === "hand") return group === "el_" + s ? code : null;
  if (v === "leg") return group === "bacak_" + s ? code : null;
  if (v === "foot") return group === "ayak_" + s ? code : null;
  return null;
}

export interface Feat {
  d: string;
  /** Only in a zoomed detail (the whole figure stays a clean line drawing). */
  zo: boolean;
  /** Under the fills (a foot's and a hand's landmarks never sit on a picked fill). */
  under: boolean;
}
/** A cut sampled: per sample the display point and the atlas codes on its two sides (null: not this cell's edge). */
export type CutSample = [number, number, string, string] | null;
export interface Box {
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}
export interface Bound {
  pts: XY[];
  grid: Map<string, XY[]>;
}

export interface Atlas {
  child: boolean;
  /** Body frame → display (the child's proportions); the inverse. */
  Wp: (p: Pt) => Pt;
  Wi: (x: number, y: number) => XY;
  /** The warp of a placed frame, as an affine map (top: the head; bot: the rest). */
  JW: (zone: "top" | "bot") => Mat;
  frames: { body: Frame };
  tree: Record<Face, Node>;
  /** Closed outlines per face (display coordinates), the fill path, the stroke path and the dashed cut. */
  polys: Record<Face, Pt[][]>;
  outD: Record<Face, string>;
  outS: Record<Face, string>;
  cutD: Record<Face, string>;
  feats: Record<Face, Feat[]>;
  navel: XY;
  cuts: Record<Face, CutSample[][]>;
  group: Record<string, string>;
  leaves: Record<Face, Leaf[]>;
  bound: Record<Face, Partial<Record<ViewKey, Bound>>>;
  box: Record<Face, Partial<Record<ViewKey, Box>>>;
  /** Display coordinates → the atlas leaf. */
  leafAt: (f: Face, x: number, y: number) => Leaf;
  /** Whether a display point is inside the face's drawing. */
  inSil: (f: Face, x: number, y: number) => boolean;
  /** The figure's hands (anatomical position) and feet, for the soft masks that hide them under a zoom. */
  figHands: { M: Mat; tilt: number }[];
  footBand: [number, number];
  /** The upright hand and the foot from above, for the small "how it is seen" glyph. */
  handGlyph: Pt[];
  footGlyph: Pt[];
}

/* ───────────────────────────── the hand (r8): one anatomical drawing, upright ─────────────────────────────
   The canonical drawing is the RIGHT PALM, upright: wrist crease centre at (0,0), fingers toward −y, the thumb toward
   +x (how the patient sees their own right palm). Units are millimetres of an adult hand. Every other hand is this
   drawing turned or mirrored: the figure's hands (palms forward, fingers down, thumbs out) turned 180° and tilted to
   follow the forearm; the back of the right hand its mirror; the left hand the mirror of the right one. */
interface Digit {
  b: XY;
  a: number;
  L: number;
  w0: number;
  w1: number;
  free?: number;
}
const HAND_FINGERS: readonly Digit[] = [
  { b: [28.5, -97], a: 6, L: 66, w0: 8.7, w1: 7.4 },
  { b: [8.5, -101], a: 1, L: 75, w0: 9.0, w1: 7.6 },
  { b: [-11, -98], a: -5.5, L: 69, w0: 8.5, w1: 7.1 },
  { b: [-29.5, -89], a: -13, L: 53, w0: 7.5, w1: 6.3 },
];
const HAND_THUMB: Digit = { b: [27, -12], a: 29, L: 104, w0: 16, w1: 11.2, free: 48 };
export interface HandGeom {
  outline: Pt[];
  webs: { p: XY; d: XY }[];
  F: Digit[];
  T: Digit;
  hw: (f: Digit, u: number) => number;
  ax: (f: Digit) => { d: XY; n: XY };
}
function handGeom(spread = 1, fatten = 1, thumbA: number | null = null): HandGeom {
  const F = HAND_FINGERS.map((f) => ({ ...f, a: f.a * spread, w0: f.w0 * fatten, w1: f.w1 * fatten }));
  const T: Digit = { ...HAND_THUMB, a: thumbA ?? HAND_THUMB.a + (spread - 1) * 6, w0: HAND_THUMB.w0 * fatten, w1: HAND_THUMB.w1 * fatten };
  const ax = (f: Digit) => ({ d: [Math.sin(rad(f.a)), -Math.cos(rad(f.a))] as XY, n: [Math.cos(rad(f.a)), Math.sin(rad(f.a))] as XY });
  // half-width along a digit: tapering to the pad, a little fuller over the two finger joints
  const hw = (f: Digit, u: number) => {
    const t = Math.max(0, Math.min(1, u / f.L));
    return f.w0 + (f.w1 - f.w0) * t + 0.45 * Math.exp(-(((t - 0.47) / 0.08) ** 2)) + 0.32 * Math.exp(-(((t - 0.74) / 0.07) ** 2)) - 0.25 * Math.exp(-(((t - 0.6) / 0.08) ** 2));
  };
  const P = (f: Digit, u: number, side: number): XY => {
    const { d, n } = ax(f);
    const w = hw(f, u) * side;
    return [f.b[0] + d[0] * u + n[0] * w, f.b[1] + d[1] * u + n[1] * w];
  };
  const edge = (f: Digit, u0: number, u1: number, side: number, k = 8) => Array.from({ length: k + 1 }, (_, i) => P(f, u0 + ((u1 - u0) * i) / k, side));
  const cap = (f: Digit) => {
    const { d, n } = ax(f);
    const r = hw(f, f.L);
    const c: XY = [f.b[0] + d[0] * (f.L - r), f.b[1] + d[1] * (f.L - r)];
    const out: XY[] = [];
    for (let i = 1; i < 8; i++) {
      const t = Math.PI * (1 - i / 8);
      const u = Math.cos(t);
      const v = Math.sin(t);
      const e = Math.sign(u) * Math.abs(u) ** 0.85;
      const s = v ** 0.8;
      out.push([c[0] + n[0] * e * r + d[0] * s * r * 1.06, c[1] + n[1] * e * r + d[1] * s * r * 1.06]);
    }
    return out;
  };
  const out: Pt[] = [];
  const webs: { p: XY; d: XY }[] = [];
  out.push([-26.2, 19, 1], [-26, 10], [-26.2, 0], [-28.6, -14], [-33.4, -32], [-37.6, -52], [-39.4, -68], [-38.6, -80]);
  const order = [3, 2, 1, 0];
  order.forEach((j, k) => {
    const f = at(F, j);
    const r = hw(f, f.L);
    out.push(...edge(f, k === 0 ? 3 : 10, f.L - r, -1));
    out.push(...cap(f));
    out.push(...edge(f, f.L - r, 10, 1));
    if (k < 3) {
      const g = at(F, at(order, k + 1));
      const p = P(f, 0, 1);
      const q = P(g, 0, -1);
      const m: XY = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2 + 2.8];
      const df = ax(f).d;
      const dg = ax(g).d;
      const bl = Math.hypot(df[0] + dg[0], df[1] + dg[1]);
      out.push(P(f, 4.5, 1), m, P(g, 4.5, -1));
      webs.push({ p: m, d: [(df[0] + dg[0]) / bl, (df[1] + dg[1]) / bl] });
    }
  });
  const ti = ax(T);
  const TP = (u: number, side: number): XY => {
    const w = hw(T, u) * side;
    return [T.b[0] + ti.d[0] * u + ti.n[0] * w, T.b[1] + ti.d[1] * u + ti.n[1] * w];
  };
  const free = T.free ?? 48;
  const iz = P(at(F, 0), -4, 1);
  const wb = TP(free, -1);
  const lp = (t: number, dx = 0, dy = 0): XY => [iz[0] + (wb[0] - iz[0]) * t + dx, iz[1] + (wb[1] - iz[1]) * t + dy];
  let s0 = free + 4;
  if (thumbA == null) {
    // the first web space: a skin fold from the index finger's base to the thumb, sagging a little toward the palm
    s0 = free + 10;
    const j = TP(s0, -1);
    const cx = j[0] - iz[0];
    const cy = j[1] - iz[1];
    const L = Math.hypot(cx, cy);
    const nx = -cy / L;
    const ny = cx / L;
    const sg = nx < 0 ? 1 : -1;
    out.push(iz, [iz[0] + cx * 0.3 + nx * sg * 2.6, iz[1] + cy * 0.3 + ny * sg * 2.6], [iz[0] + cx * 0.62 + nx * sg * 3.4, iz[1] + cy * 0.62 + ny * sg * 3.4], [iz[0] + cx * 0.88 + nx * sg * 1.6, iz[1] + cy * 0.88 + ny * sg * 1.6]);
  } else out.push(iz, lp(0.5, 0.6), [wb[0], wb[1], 1]); // the figure's small hands: a clean V
  for (let i = 0; i <= 6; i++) out.push(TP(s0 + ((T.L - hw(T, T.L) - s0) * i) / 6, -1));
  out.push(...cap(T));
  for (let i = 0; i <= 9; i++) {
    const u = (T.L - hw(T, T.L)) * (1 - i / 9) + 10 * (i / 9);
    const q = TP(u, 1);
    const b = u < 50 ? 4.6 * Math.sin((Math.PI * Math.max(0, u - 6)) / 44) : 0; // the thenar muscles bulge past the metacarpal
    out.push([q[0] + ti.n[0] * b, q[1] + ti.n[1] * b]);
  }
  out.push([36.6, -3.2], [30.6, 2], [27.2, 7.4], [26, 12.4], [26, 19, 1]);
  return { outline: out, webs, F, T, hw, ax };
}
const HAND_CUT: XY[] = [
  [14, 20],
  [0, 20.6],
  [-14, 20],
];

/* ───────────────────────────── the figure ───────────────────────────── */
const HEAD_TOP: Pt[] = [
  [200, 38], [166, 42], [136, 56], [116, 80], [105, 110], [102, 140], [103, 166, 1], [97, 167], [91, 173], [88, 187], [87.5, 206], [90, 224], [95, 238], [102, 245], [107, 247, 1],
  [111, 264], [118, 282], [131, 300], [147, 314], [157, 325], [160, 332],
]; // prettier-ignore
const HS = 0.47;
const HM: Mat = [HS, 0, 0, HS, 300 - 200 * HS, 36.58];
const AS: XY = [213, 247];
const AE: XY = [158, 402];
const AW: XY = [106, 528];
const L1 = Math.hypot(AE[0] - AS[0], AE[1] - AS[1]);
const L2 = Math.hypot(AW[0] - AE[0], AW[1] - AE[1]);
const LA = L1 + L2;
const T1: XY = [(AE[0] - AS[0]) / L1, (AE[1] - AS[1]) / L1];
const T2: XY = [(AW[0] - AE[0]) / L2, (AW[1] - AE[1]) / L2];
const armP = (s: number): XY => (s <= L1 ? [AS[0] + T1[0] * s, AS[1] + T1[1] * s] : [AE[0] + T2[0] * (s - L1), AE[1] + T2[1] * (s - L1)]);
const armT = (s: number): XY => {
  const k = ssf(L1 - 34, L1 + 30, s);
  const x = T1[0] + (T2[0] - T1[0]) * k;
  const y = T1[1] + (T2[1] - T1[1]) * k;
  const l = Math.hypot(x, y);
  return [x / l, y / l];
};
const armN = (s: number): XY => {
  const t = armT(s);
  return [-t[1], t[0]];
};
const WO0 = curve([[0, 27], [20, 27.5], [50, 25], [85, 21.5], [120, 19.5], [150, 18], [165, 17.4], [185, 19.2], [210, 18.6], [245, 14.8], [280, 12.2], [LA, 11.7]]); // prettier-ignore
const WI0 = curve([[30, 22], [45, 21.5], [75, 20.5], [110, 19.5], [140, 17.6], [160, 16.2], [180, 17.6], [205, 17.2], [240, 14], [275, 11.8], [LA, 11.6]]); // prettier-ignore
const LIMBK = 1.45;
const WO = (s: number) => (1.3 + (LIMBK - 1.3) * ssf(60, 120, s)) * WO0(s);
const WI = (s: number) => (1.12 + (LIMBK - 1.12) * ssf(70, 135, s)) * WI0(s);
const armOut = (s: number): XY => {
  const p = armP(s);
  const n = armN(s);
  const w = WO(s);
  return [p[0] + n[0] * w, p[1] + n[1] * w];
};
const armIn = (s: number): XY => {
  const p = armP(s);
  const n = armN(s);
  const w = WI(s);
  return [p[0] - n[0] * w, p[1] - n[1] * w];
};
const HSC = 0.74;
const HTILT = rad(15);
const HAND_GF = handGeom(1.3, 1.2, 29);
const HAND_GD = handGeom(1.5, 1);
const HFIG: Mat = [-HSC * Math.cos(HTILT), -HSC * Math.sin(HTILT), HSC * Math.sin(HTILT), -HSC * Math.cos(HTILT), AW[0], AW[1]];
const HAND = HAND_GF.outline.filter((p) => p[1] < -1).reverse();
const toH = (p: Pt): Pt => {
  const q = ap(HFIG, p[0], p[1]);
  return p[2] !== undefined ? [q[0], q[1], p[2]] : q;
};
const SHOULDER: Pt[] = [[277.4, 199.4], [271, 203.4], [260.6, 206.2], [247.6, 208.2], [234.6, 210.4], [222.4, 214.2], [210.4, 220.4], [199.8, 228.4], [191, 238.4]]; // prettier-ignore
const TORSO: Pt[] = [[222.4, 305], [223.8, 325], [226.2, 350], [229.2, 377], [231.4, 403], [231.8, 420], [230.4, 442], [226.8, 466], [221.2, 490], [214.8, 514], [209.8, 538], [207.4, 562]]; // prettier-ignore
const LEG_OUT0: Pt[] = [[208, 590], [207.6, 620], [209.6, 655], [213.6, 690], [218.4, 716], [221.4, 732], [222.2, 744], [221.4, 758], [218.8, 776], [216.8, 798], [218.4, 820], [222.2, 845], [226.6, 872], [230.4, 896], [232.2, 910], [231.6, 918]]; // prettier-ignore
const FOOT0: Record<"front" | "back", Pt[]> = {
  front: [
    [230.4, 926], [229.2, 936], [227.4, 947], [225.2, 957], [223.4, 966], [222.6, 972.5], [223.4, 977.8], [226.6, 980.4], [230, 979], [231.6, 975.6, 1],
    [232.4, 979.6], [235.4, 983.8], [239.8, 984.6], [242.8, 981.4], [243.6, 978.2, 1],
    [244.6, 983], [248.4, 987.4], [253.2, 987.8], [256, 984.4], [256.8, 981, 1],
    [257.8, 986], [261.6, 990.8], [266.8, 991.2], [269.8, 987.6], [270.6, 983.6, 1],
    [271.8, 989.6], [275.6, 995], [281.8, 996.8], [287.6, 994.2], [290.8, 987.4], [291.4, 977], [290.4, 965], [288.4, 953], [286, 942], [283.4, 931],
  ],
  back: [[229.4, 925], [230.8, 934], [230.4, 944], [229.2, 955], [229.4, 966], [231.8, 976], [237, 984.6], [244.8, 989.6], [253.4, 991.6], [262, 990.6], [269.8, 986.4], [276, 979], [280.2, 969], [282.2, 957], [282.6, 945], [282, 935], [282.8, 926]],
}; // prettier-ignore
const LEG_IN0: Pt[] = [[281.2, 918], [280.2, 910], [279.2, 900], [280.2, 884], [283.8, 860], [287.8, 836], [289.8, 814], [289, 794], [286.2, 775], [284.6, 758], [285.2, 742], [286.4, 726], [288.6, 706], [291.6, 680], [294.6, 650], [297.4, 620], [299.2, 600], [300, 588, 1]]; // prettier-ignore
const withC = (p: Pt, x: number, y: number): Pt => (p[2] !== undefined ? [x, y, p[2]] : [x, y]);
const LEGT = (p: Pt): Pt => {
  const k = 1 + 0.08 * ssf(596, 690, p[1]);
  const ax = 255;
  return withC(p, ax + (p[0] - ax) * k, p[1]);
};
const LEG_OUT = LEG_OUT0.map(LEGT);
const LEG_IN = LEG_IN0.map(LEGT);
const FTS = 1.3;
const footS = (p: Pt): Pt => {
  const t = ssf(921, 952, p[1]);
  const k = 1 + (FTS - 1) * t;
  return withC(p, 257 + (p[0] - 257) * k - 5 * t, 926 + (p[1] - 926) * (1 + (FTS - 1) * ssf(921, 940, p[1])));
};
const FOOT = { front: FOOT0.front.map(footS), back: FOOT0.back.map(footS) };
function halfOutline(face: "front" | "back"): Pt[] {
  const out: Pt[] = HEAD_TOP.map((p) => {
    const q = ap(HM, p[0], p[1]);
    return withC(p, q[0], q[1]);
  }).concat(SHOULDER);
  for (let s = 14; s < LA - 4; s += 13) out.push(armOut(s));
  out.push(...HAND.map(toH));
  for (let s = LA - 8; s > 40; s -= 13) out.push(armIn(s));
  const axp = armIn(38);
  out.push([axp[0], axp[1], 1]); // the armpit
  out.push(...TORSO, ...LEG_OUT, ...FOOT[face], ...LEG_IN);
  return out;
}

/* ───────────────────────────── the region atlas ───────────────────────────── */
function cross(P: XY, t: XY, h: number, bow: number): XY[] {
  const n: XY = [t[1], -t[0]];
  const pts: XY[] = [];
  for (const u of [-9, -2.4, -1.6, -1, -0.5, 0, 0.5, 1, 1.6, 2.4, 9]) {
    const b = bow * Math.exp(-1.15 * u * u);
    pts.push([P[0] + n[0] * u * h + t[0] * b, P[1] + n[1] * u * h + t[1] * b]);
  }
  return pts;
}
const BASE = sym([[150, 193], [242, 193], [250, 199.5], [258, 205.5], [268, 210.5], [280, 214], [292, 215.8], [300, 216]], 300); // prettier-ignore
const A_L: XY[] = [[240, 150], [237, 190], [234, 206], [230, 228], [226, 250], [223, 270], [221.2, 285], [220.7, 290], [218.6, 305], [215, 330], [210, 365], [204, 410], [195, 460], [180, 520], [168, 580], [165, 640], [165, 1200]]; // prettier-ignore
function headTree(face: "front" | "back"): Node {
  const F = face === "front";
  const R = F ? "sag" : "sol";
  const Lf = F ? "sol" : "sag";
  const g = "bas";
  const c = (b: string, s?: string) => leaf(s ? b + "_" + s : b, g);
  if (F) {
    // The face is cut on curves that follow its form: orbital arcs, a nose that narrows at the glabella, the
    // nasolabial folds, a cheek line down the masseter, the jaw's own curve under the ear.
    const N = sym([[-400, 325], [132, 325], [150, 331], [168, 336], [184, 338.4], [200, 339]], 200); // prettier-ignore
    const H = sym([[0, 114], [100, 114], [112, 108], [130, 99.6], [150, 94], [172, 90.6], [200, 89.6]], 200); // prettier-ignore
    const TCu: XY[] = [[150, 60], [153, 100], [155, 126], [153.4, 146], [148, 166]]; // prettier-ignore
    // (port review: the brow 3 units higher, the under-eye line 1.5 and the cheek | jaw line 6 lower, the front of the
    // ear 4 further out and the nose 2 wider than r8, so the face keeps 56 px targets on a phone inside the booth)
    const Bw = sym([[0, 167], [104, 167], [118, 169], [130, 164], [142, 157.6], [156, 154.4], [170, 155.4], [182, 160], [191, 167], [196, 172], [200, 173.6]], 200); // prettier-ignore
    const LAT: XY[] = [[118, 150], [119.4, 178], [120, 206], [120.6, 228], [122, 246], [127.4, 262], [136.6, 278], [150, 294], [160, 400]]; // prettier-ignore
    const Jl = sym([[0, 250], [90, 250], [110, 251], [124, 252], [132, 254], [140, 258]], 200); // prettier-ignore
    const UE = sym([[0, 202.5], [110, 202.5], [124, 204.5], [136, 208.1], [148, 211.1], [160, 212.1], [172, 210.1], [180, 205.5], [187, 200.5], [194, 197.1], [200, 196.5]], 200); // prettier-ignore
    const NSu: XY[] = [[192.2, 150], [191.8, 170], [189, 184], [184.8, 198], [180.2, 212], [176.4, 226]]; // prettier-ignore
    const NSl: XY[] = [[176.4, 226], [175, 238], [173, 250], [173, 262], [170.4, 274], [166, 288], [161.6, 304], [158.4, 320], [157, 400]]; // prettier-ignore
    const Nb = sym([[150, 268], [174, 266], [184, 270.6], [192, 274], [200, 273]], 200); // prettier-ignore
    const J = sym([[0, 256], [124, 256], [132, 259], [142, 265], [152, 273], [160, 282], [166, 292], [200, 304]], 200); // prettier-ignore
    // Port review fix: the neck's front is cut in three (the signed regions boyun_yan_sag, boyun_on, boyun_yan_sol):
    // two curves along the front edge of each sternocleidomastoid, from under the jaw to the collarbone's inner end.
    const SCM: XY[] = [[178, 300], [177, 340], [175.6, 360], [172.6, 380], [168.4, 400], [163, 420], [156, 460]]; // prettier-ignore
    const cheek = (s: string) => Yn(J, c("yanak", s), c("cene", s));
    const lat = (s: string) => Yn(Jl, c("kulak", s), c("cene", s));
    const centre = Yn(UE, X3(NSu, 200, c("goz", R), c("burun"), c("goz", Lf)), X3(NSl, 200, cheek(R), Yn(Nb, c("burun"), c("agiz")), cheek(Lf)));
    const face_ = Yn(H, c("bas_tepe"), Yn(Bw, X3(TCu, 200, c("bas_sakak", R), c("bas_alin"), c("bas_sakak", Lf)), X3(LAT, 200, lat(R), centre, lat(Lf))));
    return Yn(N, face_, X3(SCM, 200, c("boyun_yan", R), c("boyun_on"), c("boyun_yan", Lf)));
  }
  const earL2: XY[] = [[90, 100], [103, 140], [116, 160], [125, 176], [130, 194], [131, 226], [129, 246], [122, 262], [108, 284], [82, 400]]; // prettier-ignore
  const earR2 = mir(earL2, 200);
  const N = sym([[-400, 300], [128, 300], [150, 309], [175, 314], [200, 315]], 200); // prettier-ignore
  const ET = sym([[0, 166], [105, 166], [130, 168], [160, 172.6], [200, 175]], 200); // prettier-ignore
  const M: XY[] = [
    [200, 0],
    [200, 600],
  ];
  const face_ = Yn(ET, Xn(M, c("bas_yan", "sol"), c("bas_yan", "sag")), Xn(M, c("bas_ense", "sol"), c("bas_ense", "sag")));
  return Yn(N, Xn(earL2, c("kulak", "sol"), Xn(earR2, face_, c("kulak", "sag"))), Xn(M, c("boyun_arka", "sol"), c("boyun_arka", "sag")));
}
const HEAD_FR: Frame = { X0: -3800, X1: 4200, Y0: -3300, Y1: 5200, sx0: 40, sx1: 360, sy0: 20, sy1: 420, st: 2, ov: 0.25 };
const BODY_FR: Frame = { X0: -1500, X1: 2100, Y0: -1500, Y1: 2500, sx0: 10, sx1: 590, sy0: 0, sy1: 1010, st: 2, ov: 0.12 };
const HAND_FR: Frame = { X0: -3000, X1: 3000, Y0: -3000, Y1: 3000, sx0: -80, sx1: 130, sy0: -215, sy1: 45, st: 1, ov: 0.3 };
const FOOT_FR: Frame = { X0: -3000, X1: 3000, Y0: -3000, Y1: 3000, sx0: -120, sx1: 320, sy0: -220, sy1: 320, st: 1, ov: 0.3 };

/* The hand views' regions, in the canonical frame (right palm, upright): the wrist band; the thumb and, on the palm,
   the thenar eminence below it; each finger; on the palm the hypothenar eminence and the centre of the palm; on the
   back one region for the back of the hand. */
function handTree(face: Face, s: string): Node {
  const G = HAND_GD;
  const c = (b: string) => leaf(b + "_" + s, "el_" + s);
  const palm = face === "hpalm";
  const wrist: XY[] = [[-200, -8], [-40, -8], [-20, -10.6], [0, -11.6], [20, -10.6], [40, -8], [200, -7]]; // prettier-ignore
  const TH: XY[] = [[8, 60], [8, -11], [9.6, -26], [13.6, -40], [20, -52], [28.6, -61], [37.6, -67.6], [44, -75], [47, -88], [50, -110], [50.6, -400]]; // prettier-ignore
  const TM: XY[] = [[-200, -96], [20, -90], [38, -76], [47, -68], [55.6, -58], [63.6, -48.4], [74, -36], [200, 60]]; // prettier-ignore
  const HY: XY[] = [[-14, 60], [-14.4, -11], [-15.8, -34], [-18.2, -58], [-21, -80], [-23.4, -120], [-23.4, -400]]; // prettier-ignore
  const W = G.webs;
  const FL: XY[] = [[-200, -82.4], [-41, -82.4], [-36, -84.6], ...W.map((w) => [w.p[0], w.p[1] + 5] as XY), [37, -88], [46, -84], [200, -84]]; // prettier-ignore
  const sep = (w: { p: XY; d: XY }): XY[] => [[w.p[0], 60], [w.p[0], w.p[1] + 5], ...[0, 14, 40, 90, 400].map((t) => [w.p[0] + w.d[0] * t, w.p[1] + w.d[1] * t] as XY)]; // prettier-ignore
  const fingers = Xn(sep(at(W, 0)), c("el_parmak5"), Xn(sep(at(W, 1)), c("el_parmak4"), Xn(sep(at(W, 2)), c("el_parmak3"), c("el_parmak2"))));
  const rest = Yn(FL, fingers, palm ? Xn(HY, c("el_hipotenar"), c("el_avuc")) : c("el_ustu"));
  return Yn(wrist, Xn(TH, rest, Yn(TM, c("basparmak"), c(palm ? "el_tenar" : "el_ustu"))), c("el_bilegi"));
}
function armTree(s: string, flip: boolean): Node {
  const Y = (p: XY[], a: Node, b: Node) => Yn(flip ? mir(p) : p, a, b);
  const k = (b: string) => leaf(b + "_" + s, "kol_" + s);
  const hand = leaf("el_" + s, "el_" + s); // on the figure the hand is one area that zooms to the hand views
  const atS = (sv: number, h: number, bow: number) => cross(armP(sv), armT(sv), h, bow);
  return Y(
    [[60, 320], [120, 312], [150, 306.4], [162, 303.6], [178, 300.4], [194, 297.4], [210, 294.2], [223.2, 291.2], [240, 288]],
    k("omuz"),
    Y(atS(L1 - 37, 30, 4.5), k("kol_ust"), Y(atS(L1 + 35, 30, 4.5), k("dirsek"), Y(atS(LA - 12, 22, 3), k("onkol"), hand))),
  ); // prettier-ignore
}
function legTree(s: string, flip: boolean): Node {
  const Y = (p: XY[], a: Node, b: Node) => Yn(flip ? mir(p) : p, a, b);
  const k = (b: string) => leaf(b + "_" + s, "bacak_" + s);
  const dn: XY = [0, 1];
  // on the figure the ankle and foot are ONE area that zooms to the foot views
  return Y(cross([254, 700], dn, 38, -11), k("uyluk"), Y(cross([254, 782], dn, 38, 11), k("diz"), Y(cross([256, 904], dn, 28, 3), k("baldir"), leaf("ayak_" + s, "ayak_" + s))));
}
function trunkTree(face: "front" | "back"): Node {
  const MID: XY[] = [
    [300, 0],
    [300, 2000],
  ];
  if (face === "front") {
    const t = (b: string) => leaf(b, "gogus_g");
    const u = (b: string) => leaf(b, "karin_g");
    const legs = Xn(MID, legTree("sag", false), legTree("sol", true));
    const C = sym([[150, 380], [222, 380], [232, 378.6], [244, 373.6], [258, 366.4], [272, 358.8], [286, 351.4], [296, 346], [300, 344.6]], 300); // prettier-ignore
    const L1c = sym([[150, 409], [226, 409], [248, 411.4], [272, 414.6], [300, 416]], 300); // prettier-ignore
    const L2c = sym([[150, 461], [226, 461], [248, 463.2], [272, 466.2], [300, 467.4]], 300); // prettier-ignore
    const P = sym([[150, 507], [212, 509], [228, 514.4], [246, 523.4], [264, 533], [282, 540.6], [300, 543.4]], 300); // prettier-ignore
    const Qc = sym([[150, 551], [208, 551], [222, 556], [240, 566.6], [258, 577], [276, 584.4], [290, 586.6], [300, 587]], 300); // prettier-ignore
    const M1: XY[] = [[268, 330], [267.6, 380], [267.4, 420], [268.2, 470], [269.6, 516], [271.4, 556]]; // prettier-ignore
    const G1: XY[] = [[270.6, 520], [271.4, 556], [273.6, 600], [276, 640]]; // prettier-ignore
    const ST: XY[] = [[286, 205], [279, 226], [273.4, 256], [271.6, 290], [273.6, 322], [279, 344], [286, 360]]; // prettier-ignore
    // Owner decision 2026-12-26 (with C-MED): the flank and the outer hip are on the FRONT face too, a strip along the
    // outline (the patient's right on the viewer's left), so the spot step opens them as the front-view cards show
    // them. Same leaf codes as the back (yan_*, kalca_*): they roll up to the same booth codes (sag_yan, sag_kalca).
    const FLF: XY[] = [[251, 360], [252, 390], [253, 420], [252.4, 450], [250, 480], [247, 505]]; // prettier-ignore
    const HPF: XY[] = [[244, 495], [240, 520], [236, 545], [233, 570], [231, 600]]; // prettier-ignore
    const flank = (inner: string, s: "sag" | "sol") => (s === "sag" ? Xn(FLF, u("yan_sag"), u(inner)) : Xn(mir(FLF), u(inner), u("yan_sol")));
    const hip = (inner: string, s: "sag" | "sol") => (s === "sag" ? Xn(HPF, u("kalca_sag"), u(inner)) : Xn(mir(HPF), u(inner), u("kalca_sol")));
    return Yn(C, X3(ST, 300, t("gogus_sag"), t("gogus_orta"), t("gogus_sol")),
      Yn(L1c, X3(M1, 300, flank("karin_ust_sag", "sag"), u("karin_mide_ustu"), flank("karin_ust_sol", "sol")),
      Yn(L2c, X3(M1, 300, flank("karin_yan_sag", "sag"), u("karin_gobek"), flank("karin_yan_sol", "sol")),
      Yn(P, X3(M1, 300, u("karin_alt_sag"), u("karin_kasik_ortasi"), u("karin_alt_sol")),
      Yn(Qc, X3(G1, 300, hip("kasik_sag", "sag"), u("cinsel_bolge"), hip("kasik_sol", "sol")), legs))))); // prettier-ignore
  }
  const t = (b: string) => leaf(b, "sirt_g");
  const u = (b: string) => leaf(b, "bel_g");
  const legs = Xn(MID, legTree("sol", false), legTree("sag", true));
  const B1 = sym([[150, 352], [226, 352], [246, 354.4], [270, 359], [300, 362]], 300); // prettier-ignore
  const B2 = sym([[150, 464], [226, 464], [244, 466.6], [268, 474], [300, 484]], 300); // prettier-ignore
  const FL: XY[] = [[259, 340], [258.4, 362], [259.6, 392], [261.4, 420], [260.4, 448], [257.6, 484]]; // prettier-ignore
  const QB = sym([[150, 571], [212, 574], [236, 590], [258, 598], [276, 595], [290, 589.4], [300, 586.6]], 300); // prettier-ignore
  const SR: XY[] = [[279.6, 206], [275.6, 240], [273.2, 280], [274, 320], [278.6, 350], [282, 370]]; // prettier-ignore
  return Yn(B1, X3(SR, 300, t("sirt_sol"), t("sirt_orta"), t("sirt_sag")),
    Yn(B2, Xn(FL, u("yan_sol"), Xn(mir(FL), Xn(MID, u("bel_sol"), u("bel_sag")), u("yan_sag"))),
    Yn(QB, Xn(MID, u("kalca_sol"), u("kalca_sag")), legs))); // prettier-ignore
}

/* ───────────────────────────── the foot views ─────────────────────────────
   Top (dorsum): the foot as the patient sees it looking down, toes up, so the RIGHT foot has its big toe on the
   screen's left. Sole: the same orientation. Side views: a medial and a lateral profile (toes, raised medial arch,
   malleolus, heel and Achilles), drawn heel at x = 0, toes toward +x, sole at y = 0, and placed by a matrix. */
const FOOT_TOES: Pt[][] = [
  [[-58, 46], [-57, 30], [-54, 15], [-48, 5], [-39, -1.5], [-29, -2.5], [-22, 2], [-18.5, 11], [-17, 22, 1]],
  [[-16, 10], [-13, 0], [-8, -6], [-2, -7.5], [3, -5], [6, 2], [7, 13], [7.5, 27, 1]],
  [[9, 14], [11, 5], [15, 0], [20, -0.5], [24, 3], [26, 11], [27, 20], [27.5, 32, 1]],
  [[29, 22], [31, 14], [35, 10], [40, 10.5], [43, 15], [44, 25], [44.5, 38, 1]],
  [[46, 31], [48, 26], [52, 23], [56, 24], [59, 30], [60, 40], [60, 52]],
]; // prettier-ignore
const TOEPTS = FOOT_TOES.flat();
const FOOT_BACK: Pt[] = [[20, -160, 1], [19, -136], [18, -112], [17, -92], [15, -75], [11, -60], [5, -47], [0, -34], [-1.5, -22], [1, -11], [7, -3.5], [17, 0.8], [30, 2.4]]; // prettier-ignore
type FootFace = "ftop" | "fsole" | "fmed" | "flat";
const FOOT_ART: Record<FootFace, Pt[]> = {
  ftop: [[-30, 258, 1], [-33.5, 246], [-38.5, 233], [-42, 220], [-41.6, 207], [-42.6, 193], [-46, 175], [-51, 155], [-56, 133], [-60, 112], [-62.6, 94], [-63.4, 78], [-61.6, 62],
    ...TOEPTS, [62, 66], [63.6, 82], [63, 100], [60.4, 122], [56.4, 146], [51.6, 170], [47.6, 192], [46.4, 208], [47, 222], [43.6, 236], [38.6, 248], [34, 258, 1]],
  fsole: [[0, 272], [-14, 270], [-26, 263], [-34, 250], [-38, 234], [-36.6, 216], [-35.2, 200], [-37, 184], [-42, 166], [-49, 146], [-55.6, 124], [-60.6, 104], [-63, 86], [-63, 72], [-60.6, 60],
    ...TOEPTS, [61, 66], [63, 84], [62, 104], [59, 126], [55, 148], [51, 170], [47, 192], [43, 214], [40, 234], [35, 250], [26, 263], [14, 270]],
  fmed: [...FOOT_BACK, [46, 2.4], [58, 1.2], [70, -3], [84, -9.5], [100, -15], [118, -18], [136, -17], [152, -12.5], [166, -6.5], [178, -1.8], [190, 1.4], [202, 2.6], [213, 1.8],
    [220, -0.4], [226, -0.8], [233, 0.8], [242, 2], [251, 1.6], [259, -1], [265, -5.5], [268, -11.5], [267.4, -17.5], [264, -22.5], [257.5, -26], [248, -28.4], [236, -29.6],
    [224, -30.8], [213, -33.4], [204, -37], [190, -43.4], [174, -53], [158, -61.6], [142, -68.4], [128, -73.4], [116, -78.4], [107.6, -86], [102, -98], [99, -112], [97, -128], [96, -144], [95, -160, 1]],
  flat: [...FOOT_BACK, [50, 2.8], [80, 3], [108, 2.4], [124, 1.2], [140, 2], [164, 2.8], [188, 3], [204, 2.6], [214, 1.6], [222, 0.4], [229, -1.4], [233.6, -5], [235, -9.2], [233.6, -12.4, 1],
    [239.4, -13.2], [245, -15.4], [248, -19.2], [247.6, -22.8, 1], [253, -23.4], [259.6, -25.6], [263.4, -29.6], [263.2, -34.4], [259, -38.4], [250.6, -40.6],
    [238, -41.2], [226, -42], [214, -43.8], [204, -46.6], [190, -52.4], [174, -61], [158, -68.4], [142, -74.6], [128, -79.6], [117, -84.8], [109, -92.4], [103, -104], [99.6, -118], [97.4, -133], [96.4, -147], [96, -160, 1]],
}; // prettier-ignore
const FOOT_CUT: Partial<Record<FootFace, XY[]>> = {
  ftop: [[22, 262.6], [2, 264.6], [-16, 262.6]],
  fmed: [[76, -163.8], [40, -163.8]],
  flat: [[76, -163.8], [40, -163.8]],
}; // prettier-ignore
const FOOT_POLY = (f: FootFace): Pt[] => FOOT_ART[f].concat(FOOT_CUT[f] ?? []);
function footTree(f: FootFace, side: string): Node {
  const c = (b: string) => leaf(b + "_" + side, "ayak_" + side);
  const toes = (line: XY[], rest: Node) => Yn(line, Xn([[-17, -80], [-17, 22], [-18, 50], [-19.5, 80], [-21, 120]], c("ayak_parmak1"), c("ayak_parmak25")), rest); // prettier-ignore
  if (f === "ftop")
    return toes(
      [[-140, 90], [-62, 82], [-40, 70], [-17, 60], [7, 62], [27.5, 66], [44.5, 72], [62, 82], [140, 94]],
      Yn([[-140, 128], [-62, 128], [-40, 129], [-20, 132.6], [0, 136.6], [20, 141], [40, 146], [62, 150.6], [140, 156]], c("ayak_ustu_on"),
        Yn([[-140, 200], [-46, 198], [-24, 193], [0, 190.6], [24, 192.4], [48, 197], [140, 200]], c("ayak_ustu_orta"), c("ayak_bilegi"))),
    ); // prettier-ignore
  if (f === "fsole")
    // Port review fix: the sole's outer edge is a part of the sole (taban_dis → taban), not of the top of the foot.
    return toes(
      [[-140, 82], [-60, 72], [-40, 58], [-17, 49], [7, 52], [27.5, 57], [44.5, 64], [62, 74], [140, 86]],
      Yn([[-140, 112], [-60, 110], [-30, 109], [0, 112.6], [30, 119], [62, 128], [140, 136]], c("taban_on"),
        Yn([[-140, 214], [-40, 210], [-15, 203.6], [0, 201], [15, 203], [45, 209], [140, 213]],
          Xn([[-80, 100], [-70, 116], [-44, 128], [-16, 146], [0, 166], [3, 186], [-2, 204], [-12, 220], [-30, 240]], c("taban_kemer"), c("taban_dis")), c("topuk"))),
    ); // prettier-ignore
  const med = f === "fmed";
  const fore = Yn([[-60, -60], [48, -60], [62, -57], [78, -57.6], [94, -64], [108, -76], [120, -94], [132, -124], [140, -300]], c(med ? "ayak_bilegi_ic" : "ayak_bilegi_dis"),
    Xn([[188, -300], [190, -70], [193, -44], [197, -24], [201, -8], [203, 0], [204, 40]], c(med ? "taban_kemer" : "ayak_dis_kenar"), c(med ? "ayak_parmak1" : "ayak_parmak25"))); // prettier-ignore
  return Yn([[-60, -56], [0, -56], [22, -54.6], [40, -49], [54, -38.6], [63, -24], [68, -10], [70, 0], [72, 40], [300, 40]],
    Xn([[59, -300], [59, -160], [58, -118], [56.4, -86], [54.4, -66], [51, -54], [47, -46], [42, 0], [42, 60]], c("asil"), fore), c("topuk")); // prettier-ignore
}

/* ───────────────────────────── the anatomy cues (never region lines) ───────────────────────────── */
type RawFeat = [Pt[], number]; // flags: 1 mirrored too, 2 zoom only, 4 closed

function build(child: boolean): Atlas {
  // proportions: adult, or a child (bigger head, shorter and stockier body)
  const WP = child ? { kt: 1.22, kb: 1.07, sb: 0.86 } : { kt: 1, kb: 1, sb: 1 };
  const YW = 209;
  const kxAt = (y: number) => (y <= YW ? WP.kt : WP.kt + (WP.kb - WP.kt) * ssf(YW, YW + 46, y));
  const Wp = (p: Pt): Pt => {
    const [x, y] = p;
    const q: XY = y <= YW ? [300 + WP.kt * (x - 300), YW + WP.kt * (y - YW)] : [300 + kxAt(y) * (x - 300), YW + WP.sb * (y - YW)];
    return withC(p, q[0], q[1]);
  };
  const Wxy = (x: number, y: number): XY => {
    const p = Wp([x, y]);
    return [p[0], p[1]];
  };
  const Wi = (x: number, y: number): XY => {
    if (y <= YW) return [300 + (x - 300) / WP.kt, YW + (y - YW) / WP.kt];
    const yy = YW + (y - YW) / WP.sb;
    return [300 + (x - 300) / kxAt(yy), yy];
  };
  const JW = (zone: "top" | "bot"): Mat => (zone === "top" ? [WP.kt, 0, 0, WP.kt, 300 * (1 - WP.kt), YW * (1 - WP.kt)] : [WP.kb, 0, 0, WP.sb, 300 * (1 - WP.kb), YW * (1 - WP.sb)]);

  const tree = {} as Record<Face, Node>;
  const polys = {} as Record<Face, Pt[][]>;
  const outD = {} as Record<Face, string>;
  const outS = {} as Record<Face, string>;
  const cutD = {} as Record<Face, string>;
  for (const f of ["front", "back"] as const) {
    const P = closeHalf(halfOutline(f), 300).map(Wp);
    polys[f] = [P];
    outD[f] = smoothPath(P, true);
    outS[f] = outD[f];
    cutD[f] = "";
    const F = f === "front";
    tree[f] = Yn(BASE, mnode(HM, HEAD_FR, "top", headTree(f)), Xn(A_L, armTree(F ? "sag" : "sol", false), Xn(mir(A_L), trunkTree(f), armTree(F ? "sol" : "sag", true))));
  }
  const FEETX: XY[] = [
    [300, 0],
    [300, 2000],
  ];
  const FK = 0.34;
  const SK = 0.3;
  const CYK = child ? (WP.kb / WP.sb) * 0.93 : 1; // the child's warp squashes y below the waist: the foot keeps its shape
  const FPL: Record<FootFace, Mat> = {
    ftop: [FK, 0, 0, FK * CYK, 257, 958 - 128 * FK * CYK],
    fsole: [FK, 0, 0, FK * CYK, 343, 958 - 128 * FK * CYK],
    fmed: [-SK, 0, 0, SK * CYK, 257 + 130 * SK, 958 + 80 * SK * CYK],
    flat: [SK, 0, 0, SK * CYK, 257 - 130 * SK, 958 + 80 * SK * CYK],
  };
  const footM = (f: FootFace, side: string): Mat => (side === "sag" ? FPL[f] : mul(MIRM, FPL[f]));
  const placed = (M: Mat, P: readonly Pt[]) =>
    P.map((p) => {
      const q = Wp(ap(M, p[0], p[1]));
      return withC(p, q[0], q[1]);
    });
  for (const f of FOOTF as FootFace[]) {
    const ms = { sag: footM(f, "sag"), sol: footM(f, "sol") };
    const node = (s: "sag" | "sol") => mnode(ms[s], FOOT_FR, "bot", footTree(f, s));
    tree[f] = f === "fsole" ? Xn(FEETX, node("sol"), node("sag")) : Xn(FEETX, node("sag"), node("sol"));
    polys[f] = (["sag", "sol"] as const).map((s) => placed(ms[s], FOOT_POLY(f)));
    outD[f] = polys[f].map((P) => smoothPath(P, true)).join("");
    const cut = FOOT_CUT[f];
    const art = (s: "sag" | "sol") => placed(ms[s], FOOT_ART[f]);
    outS[f] = cut ? (["sag", "sol"] as const).map((s) => smoothPath(art(s), false)).join("") : outD[f];
    cutD[f] = cut
      ? (["sag", "sol"] as const)
          .map((s) => {
            const A = art(s);
            return smoothPath([at(A, A.length - 1), ...placed(ms[s], cut), at(A, 0)], false);
          })
          .join("")
      : "";
  }
  const HYK = child ? WP.kb / WP.sb : 1;
  const HCEN = ap(HFIG, 0, -80);
  const HUP: Mat = [HSC, 0, 0, HSC * HYK, HCEN[0], HCEN[1] + 80 * HSC * HYK];
  const HPL: Record<"hpalm" | "hback", { sag: Mat; sol: Mat }> = { hpalm: { sag: HUP, sol: mul(MIRM, HUP) }, hback: { sag: mul(MIRM, HUP), sol: HUP } };
  const HAND_POLY = (HAND_GD.outline as Pt[]).concat(HAND_CUT);
  for (const f of HANDF as ("hpalm" | "hback")[]) {
    const ms = HPL[f];
    const node = (s: "sag" | "sol") => mnode(ms[s], HAND_FR, "bot", handTree(f, s));
    tree[f] = f === "hpalm" ? Xn(FEETX, node("sag"), node("sol")) : Xn(FEETX, node("sol"), node("sag"));
    polys[f] = (["sag", "sol"] as const).map((s) => placed(ms[s], HAND_POLY));
    outD[f] = polys[f].map((P) => smoothPath(P, true)).join("");
    const art = (s: "sag" | "sol") => placed(ms[s], HAND_GD.outline);
    outS[f] = (["sag", "sol"] as const).map((s) => smoothPath(art(s), false)).join("");
    cutD[f] = (["sag", "sol"] as const)
      .map((s) => {
        const A = art(s);
        return smoothPath([at(A, A.length - 1), ...placed(ms[s], HAND_CUT), at(A, 0)], false);
      })
      .join("");
  }

  const group: Record<string, string> = {};
  const leaves = Object.fromEntries(FACES.map((f) => [f, [] as Leaf[]])) as Record<Face, Leaf[]>;
  for (const f of FACES) {
    const walk = (n: Node) => {
      if (n.t === "m") walk(n.a);
      else if (n.t) {
        walk(n.a);
        walk(n.b);
      } else {
        group[n.code] = n.g;
        leaves[f].push(n);
      }
    };
    walk(tree[f]);
  }
  const leafAt = (f: Face, x: number, y: number) => {
    const p = Wi(x, y);
    return classify(tree[f], p[0], p[1]);
  };
  const scans = Object.fromEntries(FACES.map((f) => [f, new Scan(polys[f].map((P) => outlineSamples(P, 0.7)))])) as Record<Face, Scan>;
  const inSil = (f: Face, x: number, y: number) => scans[f].inside(x, y);

  /* the anatomy cues: clavicles, navel, iliac crests, the face, the kneecap, toes; shoulder blades, spine, heel */
  const fB = (p: Pt[]) => p;
  const fFt = (p: Pt[]) => p.map(footS);
  const fLg = (p: Pt[]) => p.map(LEGT);
  const fH = (p: Pt[]) => p.map(([x, y]) => ap(HM, x, y) as Pt);
  const fF = (f: FootFace, pts: Pt[]) => pts.map(([x, y]) => ap(FPL[f], x, y) as Pt);
  const oval = (cx: number, cy: number, rx: number, ry: number): Pt[] => Array.from({ length: 10 }, (_, i) => [cx + rx * Math.cos((i * Math.PI) / 5), cy + ry * Math.sin((i * Math.PI) / 5)] as Pt);
  const handFeats = (() => {
    const G = HAND_GD;
    const fr: Pt[][] = [];
    const bk: Pt[][] = [];
    const across = (f: Digit, t: number, k: number): Pt[] => {
      const { d, n } = G.ax(f);
      const u = f.L * t;
      const w = G.hw(f, u) * k;
      const c: XY = [f.b[0] + d[0] * u, f.b[1] + d[1] * u];
      return [
        [c[0] - n[0] * w, c[1] - n[1] * w],
        [c[0] + d[0] * 0.9, c[1] + d[1] * 0.9],
        [c[0] + n[0] * w, c[1] + n[1] * w],
      ];
    };
    const nail = (f: Digit): Pt[] => {
      const { d, n } = G.ax(f);
      const r = G.hw(f, f.L);
      const e = f.L - r * 0.55;
      const c: XY = [f.b[0] + d[0] * e, f.b[1] + d[1] * e];
      const w = r * 0.62;
      const Q = (a: number, b: number): Pt => [c[0] + n[0] * a + d[0] * b, c[1] + n[1] * a + d[1] * b];
      return [Q(-w, -r * 1.75), Q(-w * 1.04, -r * 0.2), Q(-w * 0.7, r * 0.38), Q(0, r * 0.5), Q(w * 0.7, r * 0.38), Q(w * 1.04, -r * 0.2), Q(w, -r * 1.75), Q(0, -r * 1.9)];
    };
    for (const f of G.F) {
      fr.push(across(f, 0.47, 0.62), across(f, 0.75, 0.58));
      bk.push(across(f, 0.47, 0.42), nail(f));
    }
    fr.push(across(G.T, 0.74, 0.62));
    bk.push(nail(G.T));
    const H = (f: "hpalm" | "hback", p: Pt[]) => p.map(([x, y]) => ap(HPL[f].sag, x, y) as Pt);
    return { hpalm: fr.map((p): RawFeat => [H("hpalm", p), 1]), hback: bk.map((p): RawFeat => [H("hback", p), p.length === 8 ? 5 : 1]) };
  })();
  const RAW: Record<Face, RawFeat[]> = {
    front: [
      [fB([[294, 219], [284, 221.4], [270, 219.8], [256, 215.2], [244, 212.6]]), 3],
      [fB([[262, 214], [272, 218.6], [285, 220.2], [294.5, 218]]), 1],
      [fB([[227, 478], [231, 494], [237, 508], [245, 520]]), 3],
      [fH([[146, 198], [153, 193.6], [161, 192.4], [169, 194], [175.5, 198.4]]), 3],
      [fH([[148.5, 201.4], [155, 204], [162, 204.6], [169, 203.2], [174, 200.8]]), 3],
      [fH([[190.6, 249], [188.4, 253.6], [190.4, 257.6], [195, 258.4]]), 3],
      [fH([[185, 291.4], [192.6, 292.2], [200, 292.4], [207.4, 292.2], [215, 291.4]]), 2],
      [fLg([[263.4, 741.0], [261.6, 748.1], [256.8, 752.4], [250.8, 752.4], [246.0, 748.1], [244.2, 741.0], [246.0, 733.9], [250.8, 729.6], [256.8, 729.6], [261.6, 733.9]]), 7],
      [fFt([[231.6, 975.6], [232.6, 970.4]]), 3],
      [fFt([[243.6, 978.2], [244.2, 972.8]]), 3],
      [fFt([[256.8, 981], [257.2, 975.4]]), 3],
      [fFt([[270.6, 983.6], [270.8, 977.6]]), 3],
    ],
    back: [
      [fB([[268, 238], [270.4, 270], [269.4, 302], [265, 328], [258, 345], [250, 337], [242, 314], [236.6, 288], [235, 262], [240, 244], [254, 239], [268, 238]]), 3],
      [fB([[268, 247], [256, 244], [242, 241.6]]), 3],
      [fB([[234, 468], [248, 474.6], [264, 478.6], [280, 479]]), 3],
      [fB([[300, 214], [300, 262], [300.2, 330], [300, 340]]), 0],
      [fB([[300, 526], [300.4, 552], [299.8, 576], [299.4, 590]]), 0],
      [fLg([[242, 761], [254, 764.4], [266, 761]]), 3],
      [fFt([[243, 976.6], [252, 982.4], [262, 982.8], [271, 978]]), 3],
    ],
    ftop: [
      [fF("ftop", [[-46, 25], [-46.5, 14], [-42, 7.5], [-34, 6.5], [-28.5, 11], [-27.5, 22]]), 1],
      [fF("ftop", [[-10.5, 9], [-9, 2.5], [-4.5, -0.5], [0.5, 0.5], [2.5, 7]]), 1],
      [fF("ftop", [[12.5, 14], [14, 7.5], [18, 5], [22, 7], [23, 13.5]]), 1],
      [fF("ftop", [[31.5, 22], [33, 17], [36.8, 15], [40, 17], [41, 22.5]]), 1],
      [fF("ftop", [[48.5, 33], [50.5, 29], [53.5, 28], [56.3, 30], [57, 34.5]]), 1],
    ],
    fsole: [
      [fF("fsole", oval(-38, 18, 12.5, 11)), 5],
      [fF("fsole", oval(-4.5, 6, 6.5, 6.5)), 5],
      [fF("fsole", oval(17, 12, 5.8, 6)), 5],
      [fF("fsole", oval(35.5, 22, 5.2, 5.4)), 5],
      [fF("fsole", oval(52.5, 34, 4.8, 5)), 5],
    ],
    fmed: [
      [fF("fmed", oval(74, -96, 12, 11)), 5],
      [fF("fmed", [[251, -27.4], [257, -24], [262.4, -19.6]]), 1],
      [fF("fmed", [[222, -1.6], [224.6, -14], [223, -28]]), 1],
      [fF("fmed", [[86, -6], [110, -11], [136, -11], [158, -6]]), 1],
    ],
    flat: [
      [fF("flat", oval(68, -86, 13, 12)), 5],
      [fF("flat", [[227, -1], [229.4, -6.6], [228.6, -12]]), 1],
      [fF("flat", [[234, -13], [240, -21], [247.6, -23]]), 1],
      [fF("flat", [[118, 2], [124, -6], [132, -8]]), 1],
    ],
    hpalm: handFeats.hpalm,
    hback: handFeats.hback,
  }; // prettier-ignore
  const feats = {} as Record<Face, Feat[]>;
  for (const f of FACES) {
    feats[f] = [];
    for (const [pts, fl0] of RAW[f]) {
      const fl = fl0 | (isDetF(f) ? 8 : 0);
      const closed = !!(fl & 4);
      const mk = (P: Pt[]) => feats[f].push({ d: smoothPath(P.map(Wp), closed), zo: !!(fl & 2), under: !!(fl & 8) });
      mk(pts);
      if (fl & 1) mk(mir(pts));
    }
  }

  /* region lines: every cut sampled; a sample is kept where it bounds its own cell, with the codes on its two sides */
  const cutsOf = (root: Node): CutSample[][] => {
    const out: CutSample[][] = [];
    const walk = (n: Node, fr: Frame, M: Mat | null) => {
      if (!n.t) return;
      if (n.t === "m") {
        walk(n.a, n.fr, M ? mul(M, n.M) : n.M);
        return;
      }
      const st = M ? 1.2 : 0.8;
      const e = M ? 0.5 : 0.35;
      const S: CutSample[] = [];
      const B = (x: number, y: number): XY => (M ? ap(M, x, y) : [x, y]);
      const push = (x: number, y: number, ax: number, ay: number, bx: number, by: number) => {
        const p = B(x, y);
        if (!reaches(root, p[0], p[1], n)) {
          S.push(null);
          return;
        }
        const a = B(ax, ay);
        const b = B(bx, by);
        const d = Wxy(p[0], p[1]);
        S.push([d[0], d[1], classify(root, a[0], a[1]).code, classify(root, b[0], b[1]).code]);
      };
      if (n.t === "y")
        for (let x = fr.sx0; x <= fr.sx1; x += st) {
          const y = n.f(x);
          push(x, y, x, y - e, x, y + e);
        }
      else
        for (let y = fr.sy0; y <= fr.sy1; y += st) {
          const x = n.f(y);
          push(x, y, x - e, y, x + e, y);
        }
      out.push(S);
      walk(n.a, fr, M);
      walk(n.b, fr, M);
    };
    walk(root, BODY_FR, null);
    return out;
  };
  const cuts = Object.fromEntries(FACES.map((f) => [f, cutsOf(tree[f])])) as Record<Face, CutSample[][]>;

  /* per view, the boundary of what can be tapped (for the halo, the camera and the side words) */
  const bound = {} as Record<Face, Partial<Record<ViewKey, Bound>>>;
  const box = {} as Record<Face, Partial<Record<ViewKey, Box>>>;
  for (const f of FACES) {
    const samp = polys[f].flatMap((P) => outlineSamples(P, 0.7));
    bound[f] = {};
    box[f] = {};
    for (const K of viewsOf(f)) {
      const mine = (c: string) => !!inView(K, c, group[c] ?? "");
      const pts = samp.filter(([x, y]) => mine(leafAt(f, x, y).code));
      if (K !== "whole") for (const S of cuts[f]) for (const s of S) if (s && !mine(s[2]) !== !mine(s[3]) && inSil(f, s[0], s[1])) pts.push([s[0], s[1]]);
      if (!pts.length) continue;
      const xs = pts.map((p) => p[0]);
      const ys = pts.map((p) => p[1]);
      box[f][K] = { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
      const grid = new Map<string, XY[]>();
      for (const p of pts) {
        const k = Math.floor(p[0] / 8) + "," + Math.floor(p[1] / 8);
        const list = grid.get(k);
        if (list) list.push(p);
        else grid.set(k, [p]);
      }
      bound[f][K] = { pts, grid };
    }
  }

  const footTop = FOOT_ART.ftop;
  return {
    child,
    Wp,
    Wi,
    JW,
    frames: { body: BODY_FR },
    tree,
    polys,
    outD,
    outS,
    cutD,
    feats,
    navel: Wxy(300, 430),
    cuts,
    group,
    leaves,
    bound,
    box,
    leafAt,
    inSil,
    figHands: [
      { M: HFIG, tilt: 15 },
      { M: mul(MIRM, HFIG), tilt: -15 },
    ],
    footBand: [Wxy(300, 900)[1], Wxy(300, 926)[1]],
    handGlyph: HAND_GD.outline,
    footGlyph: footTop,
  };
}

const cache = new Map<boolean, Atlas>();
/** The atlas for an adult or a child figure (built once). */
export function atlas(child: boolean): Atlas {
  let a = cache.get(child);
  if (!a) {
    a = build(child);
    cache.set(child, a);
  }
  return a;
}
