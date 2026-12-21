/**
 * RB-59: the body map's figure, drawn in code (no external asset). Each view has a minimalist human
 * silhouette (`body`: one continuous outline made of soft primitives) and its tap targets (`faces`): a hit
 * area per region, at least 52 units both ways in a view's 320-unit-wide frame (over 48 px at the smallest
 * drawn width of 300 px), and the soft overlay drawn for it inside the silhouette (`vis`, the hit area when
 * absent, always clipped to the outline). The regions follow the anatomical scheme of the localisation
 * overlay (owner decision 122: the nine abdominal regions on the torso, the head's regions on a head); a
 * unit test keeps the codes equal to content/overlays/localisation_tr.yaml.
 *
 * The figure faces the patient in the front views: the patient's right is on the viewer's left. In the back
 * views it is the other way round. A right-to-left page never mirrors the figure (anatomy has no reading
 * direction); only the words and controls around it follow the page.
 */
export type ViewName = "front" | "back" | "head" | "abdomen" | "arm" | "leg" | "hand" | "foot";
/** Which face of a view: the figure from the front or from the back (palm or back of hand, top or sole of foot). */
export type Face = "front" | "back";

export interface Shape {
  x: number;
  y: number;
  w: number;
  h: number;
  /** Corner radius; defaults to a third of the shorter side. */
  r?: number;
}

/** A region (or a zoom target that opens another view): its hit area, and the overlay drawn for it. */
export interface Block extends Shape {
  code?: string;
  zoom?: { view: DrawnView; side?: "sag" | "sol" };
  vis?: Shape;
}

/** A piece of a silhouette: an ellipse, a rounded rectangle (optionally turned about a point) or a path. */
export type Prim =
  | { e: readonly [number, number, number, number] }
  | { r: readonly [number, number, number, number, number]; rot?: readonly [number, number, number] }
  | { p: string };

/** The views drawn ("back" is the whole figure's back face). */
export type DrawnView = Exclude<ViewName, "back">;

export interface ViewSpec {
  width: number;
  height: number;
  /** The silhouette per face. */
  body: Partial<Record<Face, readonly Prim[]>>;
  /** Thin lines that make the silhouette read (eyes, ribs, navel, spine); never tappable. */
  marks?: Partial<Record<Face, readonly string[]>>;
  faces: Partial<Record<Face, readonly Block[]>>;
  /** Where the patient's right side is drawn, per face (for the "your right" / "your left" labels). */
  right: Partial<Record<Face, "left" | "right">>;
}

const pair = (base: string, a: Omit<Block, "code">, b: Omit<Block, "code">, rightOnLeft: boolean): Block[] => [
  { ...a, code: `${base}_${rightOnLeft ? "sag" : "sol"}` },
  { ...b, code: `${base}_${rightOnLeft ? "sol" : "sag"}` },
];
const v = (x: number, y: number, w: number, h: number): Shape => ({ x, y, w, h, r: 0 });

// ── the whole figure ──────────────────────────────────────────────────────────────────────────────────
const TORSO = "M100 100 Q160 88 220 100 Q240 106 238 130 L233 210 Q229 260 231 300 Q236 338 226 372 L94 372 Q84 338 89 300 Q91 260 87 210 L82 130 Q80 106 100 100 Z";
const FIGURE: readonly Prim[] = [
  { e: [160, 36, 30, 33] },
  { r: [146, 60, 28, 46, 12] },
  { p: TORSO },
  { r: [44, 104, 32, 228, 16], rot: [6, 60, 104] },
  { r: [244, 104, 32, 228, 16], rot: [-6, 260, 104] },
  { e: [37, 348, 15, 21] },
  { e: [283, 348, 15, 21] },
  { r: [98, 364, 58, 172, 26] },
  { r: [164, 364, 58, 172, 26] },
  { e: [122, 540, 30, 14] },
  { e: [198, 540, 30, 14] },
];

function figure(face: Face): Block[] {
  const front = face === "front";
  // Viewer's left limb is the patient's right one from the front, the left one from the back.
  const leftSide = front ? "sag" : "sol";
  const rightSide = front ? "sol" : "sag";
  const out: Block[] = [
    { x: 128, y: 4, w: 64, h: 64, r: 32, zoom: { view: "head" } },
    { x: 22, y: 108, w: 56, h: 252, r: 28, zoom: { view: "arm", side: leftSide }, vis: v(14, 100, 72, 280) },
    { x: 242, y: 108, w: 56, h: 252, r: 28, zoom: { view: "arm", side: rightSide }, vis: v(234, 100, 72, 280) },
    { x: 86, y: 364, w: 72, h: 192, r: 30, zoom: { view: "leg", side: leftSide }, vis: v(90, 366, 70, 194) },
    { x: 162, y: 364, w: 72, h: 192, r: 30, zoom: { view: "leg", side: rightSide }, vis: v(160, 366, 70, 194) },
  ];
  const neck = { x: 134, y: 70, w: 52, h: 52, r: 16, vis: v(140, 64, 40, 38) };
  if (front) {
    out.push(
      { ...neck, code: "boyun_on" },
      ...pair("gogus", { x: 82, y: 124, w: 52, h: 72, vis: v(70, 102, 64, 96) }, { x: 186, y: 124, w: 52, h: 72, vis: v(186, 102, 64, 96) }, true),
      { x: 134, y: 124, w: 52, h: 72, code: "gogus_orta", vis: v(134, 102, 52, 96) },
      { x: 82, y: 200, w: 156, h: 100, r: 22, zoom: { view: "abdomen" }, vis: v(70, 198, 180, 106) },
      ...pair("kasik", { x: 82, y: 304, w: 52, h: 56, vis: v(70, 304, 64, 70) }, { x: 186, y: 304, w: 52, h: 56, vis: v(186, 304, 64, 70) }, true),
      { x: 134, y: 304, w: 52, h: 56, code: "cinsel_bolge", vis: v(134, 304, 52, 70) },
    );
  } else {
    out.push(
      { ...neck, code: "boyun_arka" },
      ...pair("sirt", { x: 82, y: 124, w: 52, h: 72, vis: v(70, 102, 64, 96) }, { x: 186, y: 124, w: 52, h: 72, vis: v(186, 102, 64, 96) }, false),
      { x: 134, y: 124, w: 52, h: 72, code: "sirt_orta", vis: v(134, 102, 52, 96) },
      ...pair("bel", { x: 82, y: 200, w: 52, h: 52, vis: v(70, 198, 64, 54) }, { x: 186, y: 200, w: 52, h: 52, vis: v(186, 198, 64, 54) }, false),
      { x: 134, y: 200, w: 52, h: 52, code: "bel_orta", vis: v(134, 198, 52, 54) },
      ...pair("yan", { x: 82, y: 254, w: 76, h: 52, vis: v(70, 252, 90, 54) }, { x: 162, y: 254, w: 76, h: 52, vis: v(160, 252, 90, 54) }, false),
      ...pair("kalca", { x: 82, y: 308, w: 76, h: 52, vis: v(70, 306, 90, 68) }, { x: 162, y: 308, w: 76, h: 52, vis: v(160, 306, 90, 68) }, false),
    );
  }
  return out;
}

// ── the head ──────────────────────────────────────────────────────────────────────────────────────────
const HEAD: readonly Prim[] = [{ e: [160, 150, 128, 148] }, { e: [34, 200, 20, 34] }, { e: [286, 200, 20, 34] }, { p: "M112 282 Q114 320 102 360 L218 360 Q206 320 208 282 Z" }];
const FACE_MARKS = ["M104 140 Q122 128 140 140 Q122 152 104 140 Z", "M180 140 Q198 128 216 140 Q198 152 180 140 Z", "M160 168 L152 206 Q160 212 168 206", "M134 252 Q160 266 186 252"];

function head(face: Face): Block[] {
  if (face === "back")
    return [
      { x: 70, y: 0, w: 180, h: 52, r: 26, code: "bas_tepe" },
      ...pair("bas_yan", { x: 16, y: 56, w: 64, h: 104 }, { x: 240, y: 56, w: 64, h: 104 }, false),
      { x: 84, y: 56, w: 152, h: 170, r: 30, code: "bas_ense" },
      ...pair("kulak", { x: 0, y: 172, w: 52, h: 68 }, { x: 268, y: 172, w: 52, h: 68 }, false),
      { x: 104, y: 296, w: 112, h: 52, r: 20, code: "boyun_arka", vis: v(100, 286, 120, 74) },
    ];
  return [
    { x: 70, y: 0, w: 180, h: 52, r: 26, code: "bas_tepe" },
    ...pair("bas_yan", { x: 16, y: 56, w: 64, h: 52 }, { x: 240, y: 56, w: 64, h: 52 }, true),
    { x: 84, y: 56, w: 152, h: 52, r: 18, code: "bas_alin" },
    ...pair("bas_sakak", { x: 32, y: 112, w: 52, h: 56 }, { x: 236, y: 112, w: 52, h: 56 }, true),
    ...pair("goz", { x: 88, y: 112, w: 68, h: 56 }, { x: 164, y: 112, w: 68, h: 56 }, true),
    ...pair("kulak", { x: 0, y: 172, w: 52, h: 68 }, { x: 268, y: 172, w: 52, h: 68 }, true),
    ...pair("yanak", { x: 56, y: 172, w: 52, h: 56 }, { x: 212, y: 172, w: 52, h: 56 }, true),
    { x: 112, y: 172, w: 96, h: 56, r: 18, code: "burun" },
    ...pair("cene", { x: 60, y: 232, w: 52, h: 56 }, { x: 208, y: 232, w: 52, h: 56 }, true),
    { x: 116, y: 232, w: 88, h: 56, r: 18, code: "agiz" },
    ...pair("boyun_yan", { x: 96, y: 296, w: 60, h: 52, vis: v(100, 286, 60, 74) }, { x: 164, y: 296, w: 60, h: 52, vis: v(160, 286, 60, 74) }, true),
  ];
}

// ── the abdomen: the nine regions on the torso (the four quadrants follow from them) ───────────────────
const BELLY: readonly Prim[] = [{ p: "M40 0 L280 0 Q302 120 292 230 Q288 300 252 352 L68 352 Q32 300 28 230 Q18 120 40 0 Z" }];

function abdomen(): Block[] {
  const col = [30, 118, 206];
  const row = [4, 92, 180];
  const grid = [
    ["karin_ust_sag", "karin_mide_ustu", "karin_ust_sol"],
    ["karin_yan_sag", "karin_gobek", "karin_yan_sol"],
    ["karin_alt_sag", "karin_kasik_ortasi", "karin_alt_sol"],
  ];
  // The overlays tile the torso edge to edge (the outline clips them); the hit areas stay inside.
  const visX = [0, 116, 204];
  const visW = [116, 88, 116];
  const visY = [0, 90, 178];
  return [
    ...grid.flatMap((codes, r) => codes.map((code, c) => ({ x: col[c]!, y: row[r]!, w: 84, h: 84, r: 14, code, vis: v(visX[c]!, visY[r]!, visW[c]!, 88) }))),
    { x: 44, y: 268, w: 112, h: 80, r: 14, code: "kasik_sag", vis: v(0, 266, 160, 90) },
    { x: 164, y: 268, w: 112, h: 80, r: 14, code: "kasik_sol", vis: v(160, 266, 160, 90) },
  ];
}

// ── limbs, hands, feet: two side by side, the patient's right on the viewer's left ──────────────────────
const mirror = (prims: readonly Prim[]): Prim[] =>
  prims.map((p) => {
    if ("e" in p) return { e: [320 - p.e[0], p.e[1], p.e[2], p.e[3]] as const };
    if ("r" in p) {
      const [x, y, w, h, r] = p.r;
      return { r: [320 - x - w, y, w, h, r] as const, ...(p.rot ? { rot: [-p.rot[0], 320 - p.rot[1], p.rot[2]] as const } : {}) };
    }
    return p;
  });
const both = (one: readonly Prim[]): Prim[] => [...one, ...mirror(one)];

const ARM_BODY = both([{ e: [85, 32, 52, 32] }, { r: [52, 24, 66, 292, 33] }, { r: [60, 300, 50, 50, 18] }, { e: [85, 376, 40, 40] }]);
const LEG_BODY = both([{ e: [85, 32, 56, 34] }, { r: [42, 22, 86, 196, 40] }, { e: [85, 206, 40, 30] }, { r: [50, 204, 70, 160, 32] }, { r: [58, 352, 54, 56, 20] }, { e: [92, 436, 50, 28] }]);
const HAND_BODY = both([
  { r: [76, 96, 74, 142, 30] },
  { r: [80, 14, 16, 96, 8] },
  { r: [98, 2, 16, 108, 8] },
  { r: [116, 6, 16, 104, 8] },
  { r: [134, 20, 15, 90, 7] },
  { r: [46, 104, 26, 86, 13], rot: [24, 72, 190] },
  { r: [86, 228, 54, 70, 20] },
]);
const TOES: readonly Prim[] = [{ e: [116, 30, 12, 16] }, { e: [96, 22, 9, 12] }, { e: [78, 24, 8, 11] }, { e: [62, 30, 7, 10] }, { e: [50, 40, 6, 9] }];
const FOOT_TOP = both([{ r: [40, 22, 90, 176, 45] }, ...TOES, { r: [52, 190, 66, 58, 22] }]);
const FOOT_SOLE = both([{ r: [40, 22, 90, 222, 45] }, ...TOES]);

function limbs(parts: readonly [string, number, number][], x0: number, w: number): Block[] {
  return (["sag", "sol"] as const).flatMap((side, n) =>
    parts.map(([base, y, h], i) => ({ x: x0 + n * 150, y, w, h, r: 22, code: `${base}_${side}`, vis: v(x0 + n * 150 - 10, i === 0 ? 0 : y - 2, w + 20, h + 4) })),
  );
}

const ARM: [string, number, number][] = [
  ["omuz", 0, 60],
  ["kol_ust", 64, 76],
  ["dirsek", 144, 56],
  ["onkol", 204, 76],
  ["el_bilegi", 284, 52],
  ["el", 340, 76],
];
const LEG: [string, number, number][] = [
  ["kalca", 0, 60],
  ["uyluk", 64, 110],
  ["diz", 178, 56],
  ["baldir", 238, 110],
  ["ayak_bilegi", 352, 52],
  ["ayak", 408, 58],
];

function hand(face: Face): Block[] {
  // Palms forward: each thumb on the outer side (the right thumb at the viewer's far left).
  return (["sag", "sol"] as const).flatMap((side, n) => {
    const x = n === 0 ? 20 : 170;
    const thumb = n === 0 ? { x, w: 52 } : { x: 248, w: 52 };
    const palm = n === 0 ? { x: 76, w: 74 } : { x: 170, w: 74 };
    return [
      { x: x + 15, y: 0, w: 100, h: 92, r: 26, code: `parmaklar_${side}`, vis: v(x + 15, 0, 100, 104) },
      { ...thumb, y: 96, h: 84, r: 24, code: `basparmak_${side}`, vis: v(n === 0 ? thumb.x - 10 : thumb.x - 4, 90, thumb.w + 14, 120) },
      { ...palm, y: 96, h: 140, r: 24, code: `${face === "front" ? "el_avuc" : "el_ustu"}_${side}`, vis: v(palm.x, 104, palm.w, 126) },
      { x: x + 15, y: 240, w: 100, h: 56, r: 22, code: `el_bilegi_${side}`, vis: v(x + 15, 230, 100, 70) },
    ];
  });
}

function foot(face: Face): Block[] {
  return (["sag", "sol"] as const).flatMap((side, n) => {
    const x = n === 0 ? 20 : 170;
    return face === "front"
      ? [
          { x, y: 0, w: 130, h: 64, r: 26, code: `ayak_parmak_${side}`, vis: v(x, 0, 130, 56) },
          { x, y: 68, w: 130, h: 120, r: 30, code: `ayak_ustu_${side}`, vis: v(x, 56, 130, 136) },
          { x: x + 15, y: 192, w: 100, h: 56, r: 22, code: `ayak_bilegi_${side}`, vis: v(x + 15, 192, 100, 58) },
        ]
      : [
          { x, y: 0, w: 130, h: 64, r: 26, code: `ayak_parmak_${side}`, vis: v(x, 0, 130, 56) },
          { x, y: 68, w: 130, h: 100, r: 30, code: `taban_${side}`, vis: v(x, 56, 130, 116) },
          { x: x + 10, y: 172, w: 110, h: 70, r: 30, code: `topuk_${side}`, vis: v(x, 172, 130, 80) },
        ];
  });
}

export const VIEWS: Record<DrawnView, ViewSpec> = {
  front: {
    width: 320,
    height: 560,
    body: { front: FIGURE, back: FIGURE },
    marks: { front: ["M128 118 Q160 128 192 118", "M156 252 a4 4 0 1 0 8 0 a4 4 0 1 0 -8 0"], back: ["M160 108 L160 300", "M116 132 Q132 162 126 188", "M204 132 Q188 162 194 188"] },
    faces: { front: figure("front"), back: figure("back") },
    right: { front: "left", back: "right" },
  },
  head: { width: 320, height: 360, body: { front: HEAD, back: HEAD }, marks: { front: FACE_MARKS, back: ["M100 74 Q160 46 220 74"] }, faces: { front: head("front"), back: head("back") }, right: { front: "left", back: "right" } },
  abdomen: { width: 320, height: 352, body: { front: BELLY }, marks: { front: ["M50 58 Q160 118 270 58", "M156 132 a4 4 0 1 0 8 0 a4 4 0 1 0 -8 0"] }, faces: { front: abdomen() }, right: { front: "left" } },
  arm: { width: 320, height: 420, body: { front: ARM_BODY }, marks: { front: ["M64 172 Q85 166 106 172", "M214 172 Q235 166 256 172"] }, faces: { front: limbs(ARM, 30, 110) }, right: { front: "left" } },
  leg: { width: 320, height: 470, body: { front: LEG_BODY }, marks: { front: ["M64 206 Q85 214 106 206", "M214 206 Q235 214 256 206"] }, faces: { front: limbs(LEG, 30, 110) }, right: { front: "left" } },
  hand: { width: 320, height: 300, body: { front: HAND_BODY, back: HAND_BODY }, marks: { back: ["M84 112 L144 112", "M176 112 L236 112"] }, faces: { front: hand("front"), back: hand("back") }, right: { front: "left", back: "left" } },
  foot: { width: 320, height: 252, body: { front: FOOT_TOP, back: FOOT_SOLE }, faces: { front: foot("front"), back: foot("back") }, right: { front: "left", back: "left" } },
};

/** Every region code the figure draws (once, whichever view and face). */
export function drawnCodes(): Set<string> {
  const out = new Set<string>();
  for (const view of Object.values(VIEWS)) for (const blocks of Object.values(view.faces)) for (const b of blocks ?? []) if (b.code) out.add(b.code);
  return out;
}

/** The views that draw `code`, the first one being where the map opens for it. */
export function viewsOf(code: string): DrawnView[] {
  return (Object.keys(VIEWS) as DrawnView[]).filter((name) => Object.values(VIEWS[name].faces).some((blocks) => blocks?.some((b) => b.code === code)));
}
