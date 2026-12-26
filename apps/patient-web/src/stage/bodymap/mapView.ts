/**
 * The body map's drawing on screen (owner decision 135, ported from the approved prototype r8): one SVG holding
 * every face of the atlas, a camera that moves over it (zoom = a camera move, a turn = a cross-fade), the region
 * fills and lines drawn from the same sampled cuts (a fill never runs past its line), the hit test (the atlas plus a
 * halo outside the outline that snaps to the nearest region), the "Hangisi?" candidates, the side words' places and
 * the targets' centres (the keyboard's way in). The words and the chosen regions are the component's (BodyMap).
 *
 * Imperative on purpose: the drawing has a few thousand nodes and the camera runs every frame; React renders the
 * controls around it.
 */
import { BODYF, DETAILS, FACES, ZOOM, inView, isBack, isDetF, isFootF, isHandF, viewsOf, type Atlas, type Box, type Face, type ViewKey } from "./atlas";
import { ap, mul, rdp, smoothPath, ssf, type Frame, type Mat, type Node, type XY } from "./geom";

const NS = "http://www.w3.org/2000/svg";
export const HALO_PX = 44;
/** A tap within 1.6 s of a zoom landing, near the first tap, repeats the first tap (people tap twice to be sure). */
export const REPEAT_MS = 1600;
const SMALL_PX = 56;
const CTL_PX = 26;
/** The region every mask and filter covers: the drawing with a margin (display units), no larger: a mask or a blur
 *  is a bitmap of its region at the screen's scale, and a needlessly large one costs a kiosk its memory. */
const REG = { x: -60, y: -60, width: 720, height: 1160 };

export interface ViewState {
  view: "whole" | "head" | "chest" | "abd" | "arm" | "hand" | "leg" | "foot";
  face: Face;
  side: "sag" | "sol";
}
export const keyOf = (s: ViewState): ViewKey => (s.view === "whole" ? "whole" : s.view === "head" || s.view === "chest" || s.view === "abd" ? s.view : (`${s.view}_${s.side}` as ViewKey));

/** What this instance offers: a leaf's region (a display code) or null (drawn, not offered); a figure part's way. */
export interface Offer {
  region(leaf: string): string | null;
  /** On the whole figure: zoom into the part, pick a code at once, or nothing. */
  part(group: string): { zoom: ViewKey } | { pick: string } | null;
}

export interface Hit {
  leaf: string;
  /** The region identity in the view ("g:…" a part of the whole figure). */
  rid: string;
  /** The display code it picks (null: it zooms). */
  code: string | null;
  zoom: ViewKey | null;
  x: number;
  y: number;
  snapped: boolean;
  ppu: number;
}
export interface Target {
  /** A display code (a region) or "zoom:<view>" (a part of the whole figure); its centre in the zone (px). */
  id: string;
  x: number;
  y: number;
  size: number;
}
export interface Callbacks {
  view(s: ViewState): void;
  /** A tap on a region (after the picker, the halo and the repeat guard). */
  tap(code: string, hit: Hit): void;
  picker(p: { codes: string[]; near: string; x: number; y: number } | null): void;
  /** The camera came to rest: the side words can be placed and the targets measured. */
  settled(): void;
}

type Mix = {
  crisp?: boolean;
  face: Record<string, number>;
  lines: Record<string, number>;
  close: Record<string, number>;
  oAll: number;
  oAllF: number;
  from: ViewKey | null;
  oFrom: number;
  to: ViewKey | null;
  oTo: number;
  oToF?: number;
  footHide?: Record<string, number>;
  handHide?: Record<string, number>;
};
type Cam = { x: number; y: number; w: number; h: number };
type Anim = { from: Cam; to: Cam; K0: ViewKey; K1: ViewKey; f0: Face; f1: Face; zoom: boolean; t0: number; dur: number; anchor: Anchor | null };
type Anchor = { x: number; y: number; cx: number; cy: number; leaf: string; code: string | null };

const ghostOf = (K: ViewKey) => (K === "whole" ? 1 : 0);
const cb = (x1: number, y1: number, x2: number, y2: number) => {
  const A = (a: number, b: number) => 1 - 3 * b + 3 * a;
  const B = (a: number, b: number) => 3 * b - 6 * a;
  const C = (a: number) => 3 * a;
  const f = (t: number, a: number, b: number) => ((A(a, b) * t + B(a, b)) * t + C(a)) * t;
  const df = (t: number, a: number, b: number) => 3 * A(a, b) * t * t + 2 * B(a, b) * t + C(a);
  return (x: number) => {
    if (x <= 0 || x >= 1) return x;
    let t = x;
    for (let i = 0; i < 8; i++) {
      const d = df(t, x1, x2);
      if (Math.abs(d) < 1e-6) break;
      t -= (f(t, x1, x2) - x) / d;
    }
    return f(t, y1, y2);
  };
};
const EZ = cb(0.42, 0, 0.18, 1);

interface FaceEls {
  g: SVGGElement;
  grp: SVGGElement[];
  lines: Partial<Record<ViewKey, SVGPathElement>>;
  seps: Partial<Record<ViewKey, SVGPathElement>>;
  edges: Partial<Record<ViewKey, SVGPathElement>>;
  close: Partial<Record<ViewKey, SVGPathElement>>;
  closeE: Partial<Record<ViewKey, SVGPathElement>>;
  fills: Map<string, SVGRectElement[]>;
  MS: MaskEls;
  MF: MaskEls;
  MW: MaskEls;
  fh: SVGRectElement | null;
  hh: SVGGElement | null;
  lkey: Partial<Record<ViewKey, string>>;
}
interface MaskEls {
  all: SVGRectElement;
  uFrom: SVGUseElement;
  uTo: SVGUseElement;
}

export class MapView {
  readonly state: ViewState = { view: "whole", face: "front", side: "sag" };
  private readonly F = {} as Record<Face, FaceEls>;
  private readonly leafOf = new WeakMap<SVGRectElement, string>();
  private readonly clips = new Map<Node, [string, string]>();
  private cid = 0;
  private cam: Cam | null = null;
  private anim: Anim | null = null;
  private lockUntil = 0;
  private armAt = 0;
  private rep: { cx: number; cy: number; until: number; r: number; hint: string | null } | null = null;
  private down: { h: Hit; x: number; y: number } | null = null;
  private sel = new Set<string>();
  private picking: string[] | null = null;
  private hintT = 0;
  private sizes: { key: string; v: Record<string, { s: number; x: number; y: number }> } = { key: "", v: {} };
  private inking = 0;
  private readonly off: (() => void)[] = [];
  reduced = false;
  /** The spot step (owner decision 2026-12-26): the view is locked on one region and every tap is a point, reported as
   *  it lands (no "which one?", no zoom, no sideways turn). The step decides what a tap on another part means. */
  focusOnly = false;
  /** Screen rectangles of the floating controls the drawing must stay clear of. */
  reserved: () => DOMRect[] = () => [];
  topRoom: () => number = () => 0;

  constructor(
    private readonly svg: SVGSVGElement,
    private readonly zone: HTMLElement,
    private readonly A: Atlas,
    private offer: Offer,
    private readonly cbk: Callbacks,
    private readonly id: string,
  ) {
    this.build();
    const on = <K extends keyof HTMLElementEventMap>(t: K, fn: (e: HTMLElementEventMap[K]) => void) => {
      zone.addEventListener(t, fn);
      this.off.push(() => zone.removeEventListener(t, fn));
    };
    on("pointerdown", (e) => this.onDown(e));
    on("pointerup", (e) => this.onUp(e));
    on("pointercancel", () => this.clearPress());
    on("pointerleave", (e) => {
      this.clearPress();
      if (e.pointerType === "mouse") this.down = null;
    });
  }

  destroy() {
    this.anim = null;
    for (const f of this.off) f();
    window.clearTimeout(this.hintT);
    this.svg.replaceChildren();
  }

  private el<K extends keyof SVGElementTagNameMap>(tag: K, attrs: Record<string, string | number>, parent?: Element): SVGElementTagNameMap[K] {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, String(attrs[k]));
    if (parent) parent.appendChild(e);
    return e;
  }

  /* ───────────────────────────── the drawing ───────────────────────────── */
  private build() {
    const { A, svg, id } = this;
    svg.replaceChildren();
    const defs = this.el("defs", {}, svg);
    const pt = this.el("pattern", { id: `${id}hatch`, patternUnits: "userSpaceOnUse", width: 6, height: 6, patternTransform: "rotate(45)" }, defs);
    this.el("rect", { width: 6, height: 6, class: "bm-hatch-bg" }, pt);
    this.el("rect", { width: 2.6, height: 6, class: "bm-hatch-fg" }, pt);
    for (const f of FACES) this.el("path", { d: A.outD[f] }, this.el("clipPath", { id: `${id}sil_${f}`, clipPathUnits: "userSpaceOnUse" }, defs));
    const poly = (a: XY[]) => a.map((p) => p[0].toFixed(2) + " " + p[1].toFixed(2)).join("L");
    const W = (p: XY): XY => {
      const q = A.Wp(p);
      return [q[0], q[1]];
    };
    const clipIds = (node: Node, fr: Frame, body: boolean): [string, string] => {
      const had = this.clips.get(node);
      if (had) return had;
      if (node.t !== "x" && node.t !== "y") throw new Error("not a cut");
      const s: XY[] = [];
      const o = fr.ov;
      if (node.t === "y") for (let x = fr.sx0; x <= fr.sx1 + 1e-6; x += fr.st) s.push([x, node.f(x)]);
      else for (let y = fr.sy0; y <= fr.sy1 + 1e-6; y += fr.st) s.push([node.f(y), y]);
      const first = s[0] as XY;
      const last = s[s.length - 1] as XY;
      let Ap: XY[];
      let Bp: XY[];
      if (node.t === "y") {
        Ap = [[fr.X0, fr.Y0], [fr.X0, first[1] + o], ...s.map((p): XY => [p[0], p[1] + o]), [fr.X1, last[1] + o], [fr.X1, fr.Y0]];
        Bp = [[fr.X0, fr.Y1], [fr.X0, first[1] - o], ...s.map((p): XY => [p[0], p[1] - o]), [fr.X1, last[1] - o], [fr.X1, fr.Y1]];
      } else {
        Ap = [[fr.X0, fr.Y0], [first[0] + o, fr.Y0], ...s.map((p): XY => [p[0] + o, p[1]]), [last[0] + o, fr.Y1], [fr.X0, fr.Y1]];
        Bp = [[fr.X1, fr.Y0], [first[0] - o, fr.Y0], ...s.map((p): XY => [p[0] - o, p[1]]), [last[0] - o, fr.Y1], [fr.X1, fr.Y1]];
      } // prettier-ignore
      if (body) {
        Ap = Ap.map(W);
        Bp = Bp.map(W);
      }
      const ids: [string, string] = [`${id}c${this.cid++}`, `${id}c${this.cid++}`];
      this.el("path", { d: "M" + poly(Ap) + "Z" }, this.el("clipPath", { id: ids[0], clipPathUnits: "userSpaceOnUse" }, defs));
      this.el("path", { d: "M" + poly(Bp) + "Z" }, this.el("clipPath", { id: ids[1], clipPathUnits: "userSpaceOnUse" }, defs));
      this.clips.set(node, ids);
      return ids;
    };
    const mAttr = (zone: "top" | "bot", M: Mat) => "matrix(" + mul(A.JW(zone), M).map((v) => +v.toFixed(5)).join(" ") + ")";
    const renderFills = (root: Node, parent: Element, onLeaf: (code: string, r: SVGRectElement) => void, keep?: (code: string) => boolean) => {
      const has = (n: Node): boolean => (!n.t ? !!keep?.(n.code) : n.t === "m" ? has(n.a) : has(n.a) || has(n.b));
      const walk = (n: Node, fr: Frame, g: Element, body: boolean) => {
        if (keep && !has(n)) return;
        if (!n.t) {
          const W0 = body ? W([fr.X0, fr.Y0]) : [fr.X0, fr.Y0];
          const W1 = body ? W([fr.X1, fr.Y1]) : [fr.X1, fr.Y1];
          onLeaf(n.code, this.el("rect", { x: W0[0] as number, y: W0[1] as number, width: (W1[0] as number) - (W0[0] as number), height: (W1[1] as number) - (W0[1] as number) }, g));
          return;
        }
        if (n.t === "m") {
          walk(n.a, n.fr, this.el("g", { transform: mAttr(n.zone, n.M) }, g), false);
          return;
        }
        const [ia, ib] = clipIds(n, fr, body);
        walk(n.a, fr, this.el("g", { "clip-path": `url(#${ia})` }, g), body);
        walk(n.b, fr, this.el("g", { "clip-path": `url(#${ib})` }, g), body);
      };
      walk(root, A.frames.body, parent, true);
    };
    for (const f of FACES) {
      const g = this.el("g", { "data-face": f }, svg);
      const gF1 = this.el("g", {}, g);
      const gS1 = this.el("g", {}, g);
      const gF2 = this.el("g", {}, g);
      const gS2 = this.el("g", {}, g);
      this.el("path", { d: A.outD[f], class: "bm-sf" }, gF1);
      const ft = this.el("g", {}, gS2);
      const fg = this.el("g", { "clip-path": `url(#${id}sil_${f})` }, gF2);
      const lg = this.el("g", { "clip-path": `url(#${id}sil_${f})` }, gS2);
      const fills = new Map<string, SVGRectElement[]>();
      renderFills(A.tree[f], fg, (code, r) => {
        r.setAttribute("class", "bm-rf");
        r.dataset.leaf = code;
        this.leafOf.set(r, code);
        const list = fills.get(code);
        if (list) list.push(r);
        else fills.set(code, [r]);
      });
      for (const ft0 of A.feats[f]) this.el("path", { d: ft0.d, class: ft0.zo ? "bm-feat bm-zo" : "bm-feat" }, ft0.under ? gS1 : ft);
      if (f === "front") this.el("circle", { cx: A.navel[0], cy: A.navel[1], r: 2.6 * (A.child ? 0.86 : 1), class: "bm-feat" }, ft);
      this.el("path", { d: A.outS[f], class: "bm-ol" }, gS2);
      if (A.cutD[f]) this.el("path", { d: A.cutD[f], class: "bm-cut" }, gS2);
      const cg = this.el("g", { "clip-path": `url(#${id}sil_${f})` }, g);
      const R: FaceEls = { g, grp: [gF1, gS1, gF2, gS2], lines: {}, seps: {}, edges: {}, close: {}, closeE: {}, fills, MS: null!, MF: null!, MW: null!, fh: null, hh: null, lkey: {} };
      for (const K of viewsOf(f)) {
        R.lines[K] = this.el("path", { d: "", class: "bm-rl" }, lg);
        R.seps[K] = this.el("path", { d: "", class: "bm-sep" }, lg);
        R.edges[K] = this.el("path", { d: "", class: "bm-eg" }, lg);
        if (K !== "whole") {
          R.close[K] = this.el("path", { d: "", class: K === "head" ? "bm-cl" : "bm-rl" }, cg);
          R.closeE[K] = this.el("path", { d: "", class: "bm-eg" }, cg);
        }
      }
      const mkM = (mid: string): MaskEls => {
        const mk = this.el("mask", { id: mid, maskUnits: "userSpaceOnUse", ...REG }, defs);
        return { all: this.el("rect", { ...REG, fill: "#fff" }, mk), uFrom: this.el("use", {}, mk), uTo: this.el("use", {}, mk) };
      };
      R.MS = mkM(`${id}mks_${f}`);
      R.MF = mkM(`${id}mkf_${f}`);
      R.MW = mkM(`${id}mkw_${f}`);
      for (const K of viewsOf(f).filter((k) => k !== "whole")) {
        const sc = this.el("g", { id: `${id}setc_${f}_${K}` }, defs);
        renderFills(A.tree[f], sc, (_c, r) => r.setAttribute("fill", "#fff"), (c) => !!inView(K, c, A.group[c] ?? ""));
      }
      if (BODYF.includes(f)) {
        // the zoom into a hand view hides the figure's hands first (a soft oval over each): two hands never overlap
        const gd = this.el("radialGradient", { id: `${id}hhg_${f}` }, defs);
        this.el("stop", { offset: 0, "stop-color": "#000" }, gd);
        this.el("stop", { offset: 0.7, "stop-color": "#000" }, gd);
        this.el("stop", { offset: 1, "stop-color": "#000", "stop-opacity": 0 }, gd);
        const mk = this.el("mask", { id: `${id}hh_${f}`, maskUnits: "userSpaceOnUse", ...REG }, defs);
        this.el("rect", { ...REG, fill: "#fff" }, mk);
        R.hh = this.el("g", { "fill-opacity": 0 }, mk);
        for (const { M, tilt } of A.figHands) {
          const c = W(ap(M, 0, -92));
          this.el("ellipse", { cx: c[0], cy: c[1], rx: 64, ry: 84, fill: `url(#${id}hhg_${f})`, transform: `rotate(${tilt} ${c[0]} ${c[1]})` }, R.hh);
        }
        // and the zoom into a foot view hides the figure's feet first (soft, below the ankle)
        const [y0, y1] = A.footBand;
        const lg2 = this.el("linearGradient", { id: `${id}fhg_${f}`, gradientUnits: "userSpaceOnUse", x1: 0, y1: y0, x2: 0, y2: y1 }, defs);
        this.el("stop", { offset: 0, "stop-color": "#000", "stop-opacity": 0 }, lg2);
        this.el("stop", { offset: 1, "stop-color": "#000", "stop-opacity": 1 }, lg2);
        const mk2 = this.el("mask", { id: `${id}fh_${f}`, maskUnits: "userSpaceOnUse", ...REG }, defs);
        this.el("rect", { ...REG, fill: "#fff" }, mk2);
        R.fh = this.el("rect", { ...REG, fill: `url(#${id}fhg_${f})`, "fill-opacity": 0 }, mk2);
      }
      this.F[f] = R;
    }
    this.markInert();
  }

  /** The offer changed (another question): inert regions are greyed, lines and sizes recomputed. */
  setOffer(o: Offer) {
    this.offer = o;
    for (const f of FACES) this.F[f].lkey = {};
    this.sizes.key = "";
    this.markInert();
    this.refreshAll(keyOf(this.state));
  }
  private markInert() {
    for (const f of FACES) for (const [leaf, rs] of this.F[f].fills) for (const r of rs) r.classList.toggle("is-inert", !this.offer.region(leaf));
  }

  /* ───────────────────────────── views, regions ───────────────────────────── */
  /** The region identity of an atlas leaf in a view (for the lines: two leaves of one region have no line between). */
  rid(K: ViewKey, leaf: string): string | null {
    const g = this.A.group[leaf] ?? "";
    const v = inView(K, leaf, g);
    if (!v) return null;
    if (K === "whole") return v;
    return this.offer.region(leaf) ?? "x:" + leaf;
  }
  /** The leaf under a display point, if it can be tapped in the view. */
  activeAt(K: ViewKey, f: Face, x: number, y: number): string | null {
    if (!this.A.inSil(f, x, y)) return null;
    const c = this.A.leafAt(f, x, y).code;
    const g = this.A.group[c] ?? "";
    if (!inView(K, c, g)) return null;
    if (K === "whole") return this.offer.part(g) ? c : null;
    return this.offer.region(c) ? c : null;
  }
  private hitInfo(K: ViewKey, leaf: string, x: number, y: number, snapped: boolean, ppu: number): Hit {
    const g = this.A.group[leaf] ?? "";
    if (K === "whole") {
      const p = this.offer.part(g);
      return { leaf, rid: "g:" + g, code: p && "pick" in p ? p.pick : null, zoom: p && "zoom" in p ? p.zoom : null, x, y, snapped, ppu };
    }
    return { leaf, rid: this.offer.region(leaf) ?? leaf, code: this.offer.region(leaf), zoom: null, x, y, snapped, ppu };
  }
  private nearest(f: Face, K: ViewKey, x: number, y: number, R: number) {
    const B = this.A.bound[f][K];
    if (!B) return null;
    const r = Math.ceil(R / 8) + 1;
    const cx = Math.floor(x / 8);
    const cy = Math.floor(y / 8);
    let best: XY | null = null;
    let bd = R * R;
    for (let i = cx - r; i <= cx + r; i++)
      for (let j = cy - r; j <= cy + r; j++) {
        const L = B.grid.get(i + "," + j);
        if (!L) continue;
        for (const p of L) {
          const d = (p[0] - x) ** 2 + (p[1] - y) ** 2;
          if (d < bd) {
            bd = d;
            best = p;
          }
        }
      }
    return best ? { p: best, d: Math.sqrt(bd) } : null;
  }
  hitLocal(x: number, y: number, ppu: number): Hit | null {
    const f = this.state.face;
    const K = keyOf(this.state);
    let leaf = this.activeAt(K, f, x, y);
    let snapped = false;
    if (!leaf) {
      const R = HALO_PX;
      const n = this.nearest(f, K, x, y, R / ppu);
      if (n) {
        const q = n.p;
        const ux = (q[0] - x) / (n.d || 1);
        const uy = (q[1] - y) / (n.d || 1);
        for (const k of [0.7, 1.6, 3, 5, 8]) {
          const tx = q[0] + (ux * k) / ppu;
          const ty = q[1] + (uy * k) / ppu;
          leaf = this.activeAt(K, f, tx, ty);
          if (leaf) {
            x = tx;
            y = ty;
            break;
          }
        }
        if (!leaf)
          for (let a = 0; a < 16 && !leaf; a++)
            for (const k of [2, 5]) {
              const tx = q[0] + (Math.cos((a * Math.PI) / 8) * k) / ppu;
              const ty = q[1] + (Math.sin((a * Math.PI) / 8) * k) / ppu;
              leaf = this.activeAt(K, f, tx, ty);
              if (leaf) {
                x = tx;
                y = ty;
                break;
              }
            }
      }
      // else the nearest offered target within the halo (also inside the drawing, over a part that is not offered)
      if (!leaf)
        for (let r = 3; r <= R && !leaf; r += 3)
          for (let a = 0; a < 24; a++) {
            const tx = x + (Math.cos((a * Math.PI) / 12) * r) / ppu;
            const ty = y + (Math.sin((a * Math.PI) / 12) * r) / ppu;
            leaf = this.activeAt(K, f, tx, ty);
            if (leaf) {
              x = tx;
              y = ty;
              break;
            }
          }
      if (!leaf) return null;
      snapped = true;
    }
    return this.hitInfo(K, leaf, x, y, snapped, ppu);
  }
  private ctm(): DOMMatrix | null {
    return this.F[this.state.face].g.getScreenCTM?.() ?? null;
  }
  toLocal(cx: number, cy: number) {
    const m = this.ctm();
    if (!m) return null;
    const p = new DOMPoint(cx, cy).matrixTransform(m.inverse());
    return { x: p.x, y: p.y, ppu: Math.hypot(m.a, m.b) };
  }
  hitAt(cx: number, cy: number): Hit | null {
    const p = this.toLocal(cx, cy);
    return p ? this.hitLocal(p.x, p.y, p.ppu) : null;
  }
  /** Whether a screen point is inside the visible, tappable drawing of the view (tests). */
  inside(cx: number, cy: number): boolean {
    const r = this.svg.getBoundingClientRect();
    if (cx < r.left || cx > r.right || cy < r.top || cy > r.bottom) return false;
    const p = this.toLocal(cx, cy);
    return !!p && !!this.activeAt(keyOf(this.state), this.state.face, p.x, p.y);
  }
  /** The view's tappable boundary on screen (tests: the halo is measured from it). */
  boundary(): XY[] {
    const m = this.ctm();
    const B = this.A.bound[this.state.face][keyOf(this.state)];
    if (!m || !B) return [];
    const r = this.svg.getBoundingClientRect();
    return B.pts
      .map(([x, y]): XY => {
        const p = new DOMPoint(x, y).matrixTransform(m);
        return [p.x, p.y];
      })
      .filter(([x, y]) => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom);
  }
  toScreen(x: number, y: number): XY | null {
    const m = this.ctm();
    if (!m) return null;
    const p = new DOMPoint(x, y).matrixTransform(m);
    return [p.x, p.y];
  }

  /* ───────────────────────────── lines and fills ───────────────────────────── */
  private linePath(f: Face, test: (a: string, b: string) => boolean): string {
    let d = "";
    const flush = (r: XY[]) => {
      if (r.length > 1)
        d +=
          "M" +
          rdp(r, 0.05)
            .map((p) => p[0].toFixed(2) + " " + p[1].toFixed(2))
            .join("L");
    };
    for (const S of this.A.cuts[f]) {
      let run: XY[] = [];
      for (const s of S) {
        if (s && test(s[2], s[3])) run.push([s[0], s[1]]);
        else {
          flush(run);
          run = [];
        }
      }
      flush(run);
    }
    return d;
  }
  /** Every boundary stays drawn on the sampled curve that cuts the fills: blue dashes between unpicked regions, a
   *  solid edge round a picked fill, white dashes between two picked neighbours, a closing line where a detail ends. */
  private refreshLines(f: Face, K: ViewKey) {
    const R = this.F[f];
    const lines = R.lines[K];
    if (!lines) return;
    const key = [...this.sel].sort().join(",");
    if (R.lkey[K] === key) return;
    R.lkey[K] = key;
    const on = this.onLeaf(K);
    const rid = (c: string) => this.rid(K, c);
    const df = (a: string, b: string) => {
      const p = rid(a);
      const q = rid(b);
      return !!(p && q && p !== q);
    };
    lines.setAttribute("d", this.linePath(f, (a, b) => df(a, b) && !on(a) && !on(b)));
    R.edges[K]?.setAttribute("d", !this.sel.size ? "" : this.linePath(f, (a, b) => df(a, b) && on(a) !== on(b)));
    R.seps[K]?.setAttribute("d", !this.sel.size ? "" : this.linePath(f, (a, b) => df(a, b) && on(a) && on(b)));
    const close = R.close[K];
    if (close) {
      const cut = (want: boolean) => (a: string, b: string) => {
        const p = rid(a);
        const q = rid(b);
        if (!p === !q) return false;
        return K === "head" ? !want : on(p ? a : b) === want;
      };
      close.setAttribute("d", this.linePath(f, cut(false)));
      R.closeE[K]?.setAttribute("d", K === "head" ? "" : this.linePath(f, cut(true)));
    }
  }
  private refreshAll(K: ViewKey) {
    for (const f of FACES) this.refreshLines(f, K);
  }
  /** Whether an atlas leaf shows as picked in a view (the whole figure shows a pick as its whole part). */
  private onLeaf(K: ViewKey): (leaf: string) => boolean {
    const own = (leaf: string) => {
      const r = this.offer.region(leaf);
      return !!r && this.sel.has(r);
    };
    if (K !== "whole") return own;
    const parts = new Set<string>();
    for (const f of FACES) for (const leaf of this.F[f].fills.keys()) if (own(leaf)) parts.add(this.A.group[leaf] ?? "");
    for (const f of BODYF)
      for (const leaf of this.F[f].fills.keys()) {
        const p = this.offer.part(this.A.group[leaf] ?? "");
        if (p && "pick" in p && this.sel.has(p.pick)) parts.add(this.A.group[leaf] ?? "");
      }
    return (leaf) => parts.has(this.A.group[leaf] ?? "");
  }
  /** Show these display codes as picked. */
  paint(sel: Iterable<string>) {
    this.sel = new Set(sel);
    if (this.inking) return;
    this.paintNow();
  }
  private paintNow() {
    const whole = this.onLeaf("whole");
    for (const f of FACES)
      for (const [leaf, rs] of this.F[f].fills) {
        const r0 = this.offer.region(leaf);
        const direct = !!r0 && this.sel.has(r0);
        const part = BODYF.includes(f) ? this.offer.part(this.A.group[leaf] ?? "") : null;
        const picked = direct || (!!part && "pick" in part && this.sel.has(part.pick));
        const sum = whole(leaf);
        for (const r of rs) {
          if (r.classList.contains("is-on") && !picked) {
            r.classList.add("is-vis");
            window.setTimeout(() => r.classList.remove("is-vis"), 220);
          }
          r.classList.toggle("is-on", picked);
          r.classList.toggle("is-gsum", sum);
        }
      }
    const K = keyOf(this.state);
    this.refreshAll(K);
    if (this.anim) this.refreshAll(this.anim.K0);
  }
  /** The picked fill eases in from the finger (a circle that grows inside the region), then the region fills. */
  ink(h: Hit) {
    const rects = this.F[this.state.face].fills.get(h.leaf);
    if (!rects || this.reduced) return;
    const r = rects.find((q) => this.leafOf.get(q) === h.leaf) ?? rects[0];
    const host = r?.parentNode as SVGGraphicsElement | null;
    const m = host?.getCTM?.();
    const gm = this.F[this.state.face].g.getCTM?.();
    if (!host || !m || !gm) return;
    const p = new DOMPoint(h.x, h.y).matrixTransform(gm).matrixTransform(m.inverse());
    const ratio = Math.hypot(m.a, m.b) / Math.hypot(gm.a, gm.b);
    const c = this.el("circle", { cx: p.x, cy: p.y, r: 0, class: "bm-ink" }, host);
    const R = 230 / (h.ppu * ratio);
    const t0 = performance.now();
    this.inking++;
    const fr = (now: number) => {
      const u = Math.min(1, (now - t0) / 180);
      const e = 1 - Math.pow(1 - u, 3);
      c.setAttribute("r", (R * e).toFixed(2));
      if (u < 1) requestAnimationFrame(fr);
      else {
        this.inking--;
        this.paintNow();
        window.setTimeout(() => c.remove(), 30);
      }
    };
    requestAnimationFrame(fr);
  }
  /** The part the patient touched on the figure pulses once the zoom lands (a hint, not a pick). */
  hint(leaf: string) {
    const code = this.offer.region(leaf);
    const rs = [...this.F[this.state.face].fills].filter(([l]) => this.offer.region(l) === code && code).flatMap(([, r]) => r);
    if (!rs.length) return;
    window.clearTimeout(this.hintT);
    for (const r of rs) {
      r.classList.remove("is-hint");
      void r.getBoundingClientRect();
      r.classList.add("is-hint");
    }
    this.hintT = window.setTimeout(() => rs.forEach((r) => r.classList.remove("is-hint")), 1900);
  }
  private press(h: Hit) {
    const K = keyOf(this.state);
    for (const [leaf, rs] of this.F[this.state.face].fills) if ((K === "whole" ? "g:" + this.A.group[leaf] : this.offer.region(leaf)) === (K === "whole" ? h.rid : h.code)) for (const r of rs) r.classList.add("is-press");
  }
  private clearPress() {
    for (const r of this.svg.querySelectorAll(".is-press")) r.classList.remove("is-press");
  }
  candidatesShown(codes: string[] | null) {
    this.picking = codes;
    for (const r of this.svg.querySelectorAll(".is-cand")) r.classList.remove("is-cand");
    if (!codes) return;
    for (const [leaf, rs] of this.F[this.state.face].fills) if (codes.includes(this.offer.region(leaf) ?? "")) for (const r of rs) r.classList.add("is-cand");
  }

  /* ───────────────────────────── the camera ───────────────────────────── */
  private camFor(f: Face, K: ViewKey, s: number, cx: number, cy: number): Cam {
    const B = this.A.box[f][K] as Box;
    const sr = this.svg.getBoundingClientRect();
    return { x: (B.x0 + B.x1) / 2 - (cx - sr.left) / s, y: (B.y0 + B.y1) / 2 - (cy - sr.top) / s, w: sr.width / s, h: sr.height / s };
  }
  private camClear(f: Face, K: ViewKey, c: Cam, R = this.reserved()): boolean {
    const sr = this.svg.getBoundingClientRect();
    const s = sr.width / c.w;
    const P = this.A.bound[f][K]?.pts ?? [];
    const mz = this.zone.getBoundingClientRect();
    for (const p of P) {
      const X = sr.left + (p[0] - c.x) * s;
      if (X < mz.left + 5 || X > mz.right - 5) return false;
    }
    for (const r of R) {
      const l = r.left - CTL_PX;
      const t = r.top - CTL_PX;
      const rr = r.right + CTL_PX;
      const b = r.bottom + CTL_PX;
      for (const p of P) {
        const X = sr.left + (p[0] - c.x) * s;
        const Y = sr.top + (p[1] - c.y) * s;
        if (X > l && X < rr && Y > t && Y < b) return false;
      }
    }
    return true;
  }
  fit(f: Face, K: ViewKey): Cam {
    const B = this.A.box[f][K] as Box;
    const mz0 = this.zone.getBoundingClientRect();
    const TOP = /^(foot|hand)/.test(K) ? this.topRoom() : 0;
    const mz = { left: mz0.left, right: mz0.right, width: mz0.width, top: mz0.top + TOP, bottom: mz0.bottom, height: mz0.height - TOP };
    const side = f === "fmed" || f === "flat";
    const bw = B.x1 - B.x0;
    const bh = B.y1 - B.y0;
    // ≥ 24 px of halo above, below and beside the drawing stays on the map (the SVG reaches past the zone's sides)
    const PY = 25;
    const bleed = Math.max(0, (this.svg.getBoundingClientRect().width - mz0.width) / 2);
    const PX = Math.max(K === "whole" ? 6 : K === "head" ? 18 : side ? 4 : 14, 26 - bleed);
    const PXk = K !== "whole" && !side && mz.width > 600 ? Math.max(PX, 0.04 * mz.width) : PX;
    let s = Math.min((mz.width - 2 * PXk) / bw, (mz.height - 2 * PY) / bh);
    if (/^hand/.test(K)) s = Math.min(s, (0.9 * mz.width) / bw);
    if (K === "head" && mz.width > 600) s = Math.min(s, (0.9 * mz.width) / bw);
    const R = this.reserved();
    const cx = (mz.left + mz.right) / 2;
    const cy = (mz.top + mz.bottom) / 2;
    if (!R.length) return this.camFor(f, K, s, cx, cy);
    for (let i = 0; i < 40; i++) {
      const si = s * Math.pow(0.985, i);
      const top = mz.top + PY + (bh * si) / 2;
      for (const y of [cy, (cy + top) / 2, top])
        for (const dx of K === "whole" ? [0, -0.03, -0.06, 0.03, 0.06] : [0, -0.06, 0.06, -0.12, 0.12]) {
          const c = this.camFor(f, K, si, cx + dx * mz.width, y);
          if (this.camClear(f, K, c, R)) return c;
        }
    }
    return this.camFor(f, K, s * 0.55, cx, cy);
  }
  private setA(e: Element, k: string, v: string) {
    if (e.getAttribute(k) !== v) e.setAttribute(k, v);
  }
  private apply(vb: Cam, m: Mix) {
    const { id } = this;
    this.svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    for (const f of FACES) {
      const R = this.F[f];
      const o = m.face[f] ?? 0;
      R.g.style.opacity = String(+o.toFixed(3));
      R.g.style.visibility = o < 0.002 ? "hidden" : "visible";
      if (R.fh && R.hh) {
        const h = m.footHide?.[f] ?? 0;
        const hk = m.handHide?.[f] ?? 0;
        if (hk > 0.002) {
          this.setA(R.g, "mask", `url(#${id}hh_${f})`);
          this.setA(R.hh, "fill-opacity", hk.toFixed(3));
        } else if (h > 0.002) {
          this.setA(R.g, "mask", `url(#${id}fh_${f})`);
          this.setA(R.fh, "fill-opacity", h.toFixed(3));
        } else if (R.g.hasAttribute("mask")) R.g.removeAttribute("mask");
      }
      if (o < 0.002) continue;
      for (const K of Object.keys(R.lines) as ViewKey[]) {
        const v = m.lines[K] ?? 0;
        for (const e of [R.lines[K], R.seps[K], R.edges[K]]) {
          if (!e) continue;
          e.style.opacity = String(+v.toFixed(3));
          e.style.display = v < 0.002 ? "none" : "";
        }
      }
      for (const K of Object.keys(R.close) as ViewKey[]) {
        const v = m.close[K] ?? 0;
        for (const e of [R.close[K], R.closeE[K]]) {
          if (!e) continue;
          e.style.opacity = String(+v.toFixed(3));
          e.style.display = v < 0.002 ? "none" : "";
        }
      }
      if (m.oAll >= 0.999 && m.oAllF >= 0.999 && !m.from && !m.to) {
        for (const e of R.grp) if (e.hasAttribute("mask")) e.removeAttribute("mask");
      } else {
        const [g0, g1, g2, g3] = R.grp as [SVGGElement, SVGGElement, SVGGElement, SVGGElement];
        this.setA(g0, "mask", `url(#${id}mkw_${f})`);
        this.setA(g2, "mask", `url(#${id}mkf_${f})`);
        this.setA(g1, "mask", `url(#${id}mks_${f})`);
        this.setA(g3, "mask", `url(#${id}mks_${f})`);
        const setM = (M: MaskEls, oAll: number, oF: number, oT: number) => {
          this.setA(M.all, "fill-opacity", oAll.toFixed(3));
          // every detail is cut crisply, moving or at rest: a blurred mask is a large bitmap redrawn every frame of a
          // zoom, too much for a kiosk's memory (the ghost still fades by its level)
          const ref = (K: ViewKey | null) => (K ? `#${id}setc_${f}_${K}` : "");
          this.setA(M.uFrom, "href", ref(m.from));
          this.setA(M.uFrom, "opacity", oF.toFixed(3));
          this.setA(M.uTo, "href", ref(m.to));
          this.setA(M.uTo, "opacity", oT.toFixed(3));
        };
        setM(R.MS, m.oAll, m.oFrom ?? 1, m.oTo ?? 1);
        setM(R.MF, m.oAllF, m.oFrom ?? 1, m.oToF ?? m.oTo ?? 1);
        setM(R.MW, m.oAllF, m.oFrom ?? 1, m.oToF ?? m.oTo ?? 1);
      }
    }
    this.cam = vb;
  }
  private still(face: Face, K: ViewKey): Mix {
    return { crisp: K !== "whole", face: Object.fromEntries(FACES.map((f) => [f, f === face ? 1 : 0])), lines: { [K]: 1 }, close: K === "whole" ? {} : { [K]: 1 }, oAll: ghostOf(K), oAllF: ghostOf(K), from: null, oFrom: 0, to: K === "whole" ? null : K, oTo: 1 };
  }
  private frameAt(a: Anim, u: number): { vb: Cam; m: Mix } {
    const e = a.zoom ? EZ(u) : ssf(0, 1, u);
    const { from: Af, to: Bt, K0, K1 } = a;
    const w = Af.w * Math.pow(Bt.w / Af.w, e);
    const k = Math.abs(Af.w - Bt.w) < 1e-6 ? e : (Af.w - w) / (Af.w - Bt.w);
    const h = w * (Af.h / Af.w);
    const cx = Af.x + Af.w / 2 + (Bt.x + Bt.w / 2 - (Af.x + Af.w / 2)) * k;
    const cy = Af.y + Af.h / 2 + (Bt.y + Bt.h / 2 - (Af.y + Af.h / 2)) * k;
    const footX = a.zoom && a.f0 !== a.f1 && isDetF(a.f0) !== isDetF(a.f1);
    const hide = isHandF(a.f0) || isHandF(a.f1) ? "handHide" : "footHide";
    const m: Mix = { face: Object.fromEntries(FACES.map((f) => [f, 0])), lines: {}, close: {}, oAll: 1, oAllF: 1, from: null, oFrom: 1, to: null, oTo: 1 };
    const add = (f: Face, v: number) => (m.face[f] = (m.face[f] ?? 0) + v);
    // into (or out of) a foot or hand view: the figure's foot fades as the camera arrives, the drawing fades in just
    // after (a short overlap, never two at full strength, never an empty frame)
    if (footX) {
      if (isDetF(a.f1)) {
        add(a.f0, 1 - ssf(0.55, 0.82, u));
        add(a.f1, ssf(0.38, 0.68, u));
        m[hide] = { [a.f0]: ssf(0.12, 0.38, u) };
      } else {
        add(a.f0, 1 - ssf(0.3, 0.6, u));
        add(a.f1, ssf(0.18, 0.48, u));
        m[hide] = { [a.f1]: 1 - ssf(0.6, 0.86, u) };
      }
    } else {
      const fo = ssf(0, 1, u);
      add(a.f0, 1 - fo);
      add(a.f1, fo);
    }
    const lvl = () => {
      const g0 = ghostOf(K0);
      const g1 = ghostOf(K1);
      if (K0 === K1) return g1;
      if (K0 === "whole") return 1 - (1 - g1) * ssf(0.08, 0.62, u);
      if (K1 === "whole") return g0 + (1 - g0) * ssf(0.35, 0.9, u);
      return g0 + (g1 - g0) * ssf(0.1, 0.7, u);
    };
    m.oAll = lvl();
    m.oAllF = m.oAll;
    if (K0 === K1) {
      m.lines[K1] = 1;
      if (K1 !== "whole") {
        m.close[K1] = 1;
        m.to = K1;
      }
    } else {
      m.lines[K0] = 1 - ssf(0.08, 0.5, u);
      m.lines[K1] = ssf(0.42, 0.92, u);
      if (K0 !== "whole") m.close[K0] = 1 - ssf(0, 0.4, u);
      if (K1 !== "whole") m.close[K1] = ssf(0.35, 0.85, u);
      if (K0 === "whole") m.to = K1;
      else if (K1 === "whole") m.to = K0;
      else {
        m.from = K0;
        m.oFrom = 1 - ssf(0.25, 0.8, u);
        m.to = K1;
        m.oTo = Math.max(ghostOf(K0), ssf(0.05, 0.55, u));
        m.oToF = ssf(0.05, 0.55, u);
      }
    }
    return { vb: { x: cx - w / 2, y: cy - h / 2, w, h }, m };
  }
  /** After a tap that zooms, the camera moves (as far as the detail still fits) so the spot ends near the finger. */
  private anchorCam(to: Cam, f: Face, K: ViewKey, an: Anchor): Cam {
    const B = this.A.box[f][K] as Box;
    const mz = this.zone.getBoundingClientRect();
    const sr = this.svg.getBoundingClientRect();
    const s = sr.width / to.w;
    const PX = Math.max(16, 26 - Math.max(0, (sr.width - mz.width) / 2));
    const PY = 26;
    const sx = an.cx - sr.left;
    const sy = an.cy - sr.top;
    const L = mz.left - sr.left + PX;
    const Rr = mz.right - sr.left - PX;
    const Tt = mz.top - sr.top + PY;
    const Bb = mz.bottom - sr.top - PY;
    const clamp = (v: number, lo: number, hi: number) => (lo > hi ? null : Math.max(lo, Math.min(hi, v)));
    const x = clamp(an.x - sx / s, B.x1 - Rr / s, B.x0 - L / s);
    const y = clamp(an.y - sy / s, B.y1 - Bb / s, B.y0 - Tt / s);
    const c = { ...to, x: x ?? to.x, y: y ?? to.y };
    return this.camClear(f, K, c) ? c : to;
  }
  busy() {
    return !!this.anim || performance.now() < this.lockUntil;
  }
  /** A switch that appears as the map zooms must not take that same tap's click. */
  armed() {
    return performance.now() >= this.armAt;
  }
  go(next: Partial<ViewState>, opt: { anchor?: Anchor; instant?: boolean } = {}) {
    const st = this.state;
    const K0 = keyOf(st);
    const f0 = st.face;
    Object.assign(st, next);
    const backish = isBack(st.face);
    if (st.view === "foot") {
      if (!isFootF(st.face)) st.face = backish ? "fsole" : "ftop";
    } else if (st.view === "hand") {
      if (!isHandF(st.face)) st.face = backish ? "hback" : "hpalm";
    } else if (isDetF(st.face)) st.face = backish ? "back" : "front";
    const K1 = keyOf(st);
    const f1 = st.face;
    this.cbk.picker(null);
    this.candidatesShown(null);
    this.refreshAll(K1);
    this.zone.classList.remove("is-gs");
    this.cbk.view({ ...st });
    let to = this.fit(f1, K1);
    if (opt.anchor && K1 !== "whole" && !/^(foot|hand)/.test(K1)) to = this.anchorCam(to, f1, K1, opt.anchor);
    if (!this.cam || opt.instant) {
      this.anim = null;
      this.lockUntil = 0;
      delete this.zone.dataset.moving;
      this.zone.classList.toggle("is-gs", K1 === "whole");
      this.zone.dataset.view = K1;
      this.apply(to, this.still(f1, K1));
      this.settle();
      return;
    }
    const zoom = K0 !== K1;
    const dur = this.reduced ? 1 : zoom ? 620 : 420;
    this.anim = { from: this.reduced ? to : this.cam, to, K0, K1, f0, f1, zoom: zoom && !this.reduced, t0: performance.now(), dur, anchor: opt.anchor ?? null };
    this.lockUntil = performance.now() + dur + 250;
    this.zone.dataset.view = K1;
    this.zone.dataset.moving = "";
    requestAnimationFrame(this.tick);
  }
  private readonly tick = (now: number) => {
    const a = this.anim;
    if (!a) return;
    const u = Math.min(1, (now - a.t0) / a.dur);
    const fr = this.frameAt(a, u);
    this.apply(fr.vb, fr.m);
    if (u < 1) {
      requestAnimationFrame(this.tick);
      return;
    }
    this.anim = null;
    this.apply(a.to, this.still(a.f1, a.K1));
    this.zone.classList.toggle("is-gs", a.K1 === "whole");
    delete this.zone.dataset.moving;
    if (a.anchor && this.rep) this.rep.until = performance.now() + REPEAT_MS; // the 1.6 s count from when the zoom lands
    if (a.anchor && this.offer.region(a.anchor.leaf) && !this.sel.has(this.offer.region(a.anchor.leaf) ?? "") && inView(a.K1, a.anchor.leaf, this.A.group[a.anchor.leaf] ?? "")) {
      this.hint(a.anchor.leaf);
      if (this.rep) this.rep.hint = a.anchor.leaf;
    }
    this.settle();
  };
  private settle() {
    this.sizes.key = "";
    this.sizedFor = this.zoneKey();
    this.cbk.settled();
  }
  /** The map's box changed size: the camera is fitted again. */
  relayout() {
    if (!this.cam) return;
    const K = keyOf(this.state);
    const to = this.fit(this.state.face, K);
    if (this.anim) {
      this.anim.to = to;
      return;
    }
    // nothing moved: no new frame, no new targets (a resize storm must not become a render storm)
    const c = this.cam;
    if (Math.abs(c.x - to.x) + Math.abs(c.y - to.y) + Math.abs(c.w - to.w) + Math.abs(c.h - to.h) < 0.01 && this.sizedFor === this.zoneKey()) return;
    this.apply(to, this.still(this.state.face, K));
    this.settle();
  }
  private sizedFor = "";
  private zoneKey() {
    const z = this.zone.getBoundingClientRect();
    return `${Math.round(z.left)},${Math.round(z.top)},${Math.round(z.width)},${Math.round(z.height)}`;
  }

  /* ───────────────────────────── input ───────────────────────────── */
  private onDown(e: PointerEvent) {
    this.down = null;
    if (this.busy()) return; // the map is moving: the first tap already did its work
    // the controls floating over the map (the way back, Ön | Arka, "which one?") are not the drawing
    if ((e.target as Element | null)?.closest?.(".bm-pick, .bm-bar")) return;
    if (this.picking) {
      this.cbk.picker(null);
      this.candidatesShown(null);
    }
    const h = this.hitAt(e.clientX, e.clientY);
    if (!h) return;
    this.down = { h, x: e.clientX, y: e.clientY };
    this.press(h);
  }
  private onUp(e: PointerEvent) {
    const d = this.down;
    if (!d) return;
    this.clearPress();
    this.down = null;
    const sdx = e.clientX - d.x;
    const sdy = e.clientY - d.y;
    const f = this.state.face;
    // a sideways swipe turns the figure (one thumb, no reach to the switch)
    if (!this.focusOnly && Math.abs(sdx) > 56 && Math.abs(sdx) > 2 * Math.abs(sdy) && (BODYF.includes(f) || isHandF(f))) {
      this.go({ face: f === "front" || f === "hpalm" ? "back" : "front" });
      return;
    }
    if (Math.hypot(sdx, sdy) > 14) return;
    this.lastTap = { leaf: d.h.leaf, code: d.h.code, zoom: d.h.zoom };
    if (this.focusOnly) {
      this.cbk.tap(d.h.code ?? "", d.h);
      return;
    }
    // A repeat tap right after a zoom lands where the finger was, which may now be another part: it only repeats the
    // hint (nothing is picked by the first tap on the figure, so nothing is picked by its repeat either).
    const rep = this.rep;
    // (the tap's own time, not the handler's: a busy frame must not stretch or shrink the window)
    if (rep && e.timeStamp < rep.until && Math.hypot(d.x - rep.cx, d.y - rep.cy) < rep.r) {
      rep.until = 0;
      if (rep.hint) this.hint(rep.hint);
      this.guarded++;
      return;
    }
    this.rep = null;
    if (d.h.zoom) {
      const [v, s] = d.h.zoom.split("_") as [ViewState["view"], "sag" | "sol" | undefined];
      this.armAt = performance.now() + 450;
      const mzw = this.zone.getBoundingClientRect().width;
      this.rep = { cx: d.x, cy: d.y, until: performance.now() + 60000, r: Math.max(56, 0.15 * mzw), hint: null };
      this.go({ view: v, side: s ?? this.state.side }, { anchor: { x: d.h.x, y: d.h.y, cx: d.x, cy: d.y, leaf: d.h.leaf, code: d.h.code } });
      return;
    }
    if (!d.h.code) return;
    if (this.sel.has(d.h.code)) {
      this.cbk.tap(d.h.code, d.h);
      return;
    }
    const c = this.candidates(d.h);
    if (c.length > 1) {
      this.candidatesShown(c);
      this.cbk.picker({ codes: c, near: d.h.code, x: e.clientX, y: e.clientY });
      return;
    }
    this.cbk.tap(d.h.code, d.h);
  }
  /** Tests: the last tap's target, and how many repeat taps the guard took. */
  lastTap: { leaf: string; code: string | null; zoom: ViewKey | null } | null = null;
  guarded = 0;

  /* ───────────────────────────── sizes, the picker, the keyboard targets ───────────────────────────── */
  /** Per offered target in the view: the largest square of the map inside it (screen px) and its centre. */
  regionSizes(): Record<string, { s: number; x: number; y: number }> {
    const f = this.state.face;
    const K = keyOf(this.state);
    const mz = this.zone.getBoundingClientRect();
    const cam = this.cam;
    const key = [f, K, cam?.x.toFixed(2), cam?.w.toFixed(2), mz.width, mz.height].join("|");
    if (this.sizes.key === key) return this.sizes.v;
    const m = this.ctm()?.inverse();
    if (!m || mz.width === 0) return {};
    const st = Math.max(3, Math.round(mz.width / 110));
    const nx = Math.floor(mz.width / st);
    const ny = Math.floor(mz.height / st);
    const lab: (string | null)[] = new Array(nx * ny);
    const dp = new Int32Array(nx * ny);
    const best: Record<string, { s: number; x: number; y: number }> = {};
    const idOf = (leaf: string) => {
      const h = this.hitInfo(K, leaf, 0, 0, false, 1);
      return h.code ?? (h.zoom ? "zoom:" + h.zoom : null);
    };
    for (let j = 0; j < ny; j++)
      for (let i = 0; i < nx; i++) {
        const p = new DOMPoint(mz.left + (i + 0.5) * st, mz.top + (j + 0.5) * st).matrixTransform(m);
        const leaf = this.activeAt(K, f, p.x, p.y);
        lab[j * nx + i] = leaf ? idOf(leaf) : null;
      }
    for (let j = 0; j < ny; j++)
      for (let i = 0; i < nx; i++) {
        const k = j * nx + i;
        const L = lab[k];
        if (!L) {
          dp[k] = 0;
          continue;
        }
        const v = i && j && lab[k - 1] === L && lab[k - nx] === L && lab[k - nx - 1] === L ? 1 + Math.min(dp[k - 1] ?? 0, dp[k - nx] ?? 0, dp[k - nx - 1] ?? 0) : 1;
        dp[k] = v;
        const b = best[L];
        if (!b || v * st > b.s) best[L] = { s: v * st, x: mz.left + (i + 1 - v / 2) * st, y: mz.top + (j + 1 - v / 2) * st };
      }
    this.sizes = { key, v: best };
    return best;
  }
  /** The view's targets with their centres (screen px): the keyboard's way to every region. */
  targets(): Target[] {
    const z = this.zone.getBoundingClientRect();
    return Object.entries(this.regionSizes()).map(([id, b]) => ({ id, x: b.x - z.left, y: b.y - z.top, size: b.s }));
  }
  /** A tap near the edge of a region smaller than 56 px, or on the midline between the two sides of one part,
   *  offers the 2–3 nearby choices (on-screen order). */
  candidates(h: Hit): string[] {
    const f = this.state.face;
    const K = keyOf(this.state);
    const out = new Map<string, { n: number; x: number; y: number }>();
    const add = (c: string | null, x: number, y: number) => {
      if (!c) return;
      const o = out.get(c) ?? { n: 0, x: 0, y: 0 };
      o.n++;
      o.x += x;
      o.y += y;
      out.set(c, o);
    };
    const r = 14 / h.ppu;
    add(h.code, h.x, h.y);
    for (let a = 0; a < 12; a++) {
      const x = h.x + Math.cos((a * Math.PI) / 6) * r;
      const y = h.y + Math.sin((a * Math.PI) / 6) * r;
      const leaf = this.activeAt(K, f, x, y);
      if (leaf) add(this.offer.region(leaf), x, y);
    }
    if (out.size < 2) return [];
    const ks = [...out.keys()];
    const base = (c: string) => c.replace(/_(sag|sol)$/, "");
    const sided = (c: string) => /_(sag|sol)$/.test(c);
    const paired = ks.some((a) => ks.some((b) => a !== b && base(a) === base(b) && sided(a) && sided(b)));
    const sz = this.regionSizes();
    if (!paired && !ks.some((c) => (sz[c]?.s ?? 0) < SMALL_PX)) return [];
    const top = [...out.entries()].sort((a, b) => b[1].n - a[1].n).slice(0, 3);
    const xs = top.map((e) => e[1].x / e[1].n);
    const ys = top.map((e) => e[1].y / e[1].n);
    const k = Math.max(...ys) - Math.min(...ys) > Math.max(...xs) - Math.min(...xs) ? "y" : "x";
    return top.sort((a, b) => a[1][k] / a[1].n - b[1][k] / b[1].n).map((e) => e[0]);
  }

  /** Where the two side words go: beside the drawing where it leaves the most room, never on a stroke. */
  placeSides(L: HTMLElement, R: HTMLElement, show: { l: boolean; r: boolean }, edge: "hand" | "foot" | null) {
    const off = () => {
      L.classList.remove("is-on");
      R.classList.remove("is-on");
    };
    const f = this.state.face;
    const K = keyOf(this.state);
    const m = this.ctm();
    const B = this.A.bound[f][K];
    if (!m || !B || f === "fmed" || f === "flat") return off();
    const mz = this.zone.getBoundingClientRect();
    const k = mz.width / (this.zone.offsetWidth || 1);
    const MW = this.zone.offsetWidth;
    const MH = this.zone.offsetHeight;
    const toZ = (x: number, y: number): XY => {
      const p = new DOMPoint(x, y).matrixTransform(m);
      return [(p.x - mz.left) / k, (p.y - mz.top) / k];
    };
    const polys = edge ? [this.A.polys[f][this.state.side === "sag" ? 0 : 1] ?? []] : this.A.polys[f];
    const pts: XY[] = polys.flatMap((P) => P.map((p) => toZ(p[0], p[1])));
    const bp = B.pts.map(([x, y]) => toZ(x, y));
    const ys = bp.map((p) => p[1]);
    const y0 = Math.min(...ys);
    const y1 = Math.max(...ys);
    const vis = K === "whole" ? pts.filter((p) => p[1] > -20 && p[1] < MH + 20) : bp;
    const bx = bp.map((p) => p[0]);
    const BX0 = Math.min(...bx);
    const BX1 = Math.max(...bx);
    const lw = Math.max(L.offsetWidth, R.offsetWidth);
    const lh = Math.max(L.offsetHeight, R.offsetHeight);
    const GAP = edge === "hand" ? 8 : edge ? 12 : 18;
    const PAD = edge === "hand" ? 4 : 2;
    const span = (y: number): XY => {
      let a = 1e9;
      let b = -1e9;
      for (const p of vis)
        if (Math.abs(p[1] - y) < lh / 2 + 6) {
          a = Math.min(a, p[0]);
          b = Math.max(b, p[0]);
        }
      if (a > b) {
        a = BX0 + lw + GAP;
        b = BX1 - lw - GAP;
      }
      return [a, b];
    };
    const pref = K === "whole" ? toZ(...(this.A.Wp([300, 262]).slice(0, 2) as XY))[1] : y0 + (y1 - y0) * (isFootF(f) ? 0.8 : 0.55);
    let best: { sc: number; y: number; a: number; b: number } | null = null;
    if (edge === "hand") {
      const y = Math.min(MH - lh / 2 - 4, y1 - lh / 2 + 2);
      const [a, b] = span(y);
      if (a - GAP - lw + PAD >= 0 && MW + PAD - (b + GAP + lw) >= 0) best = { sc: 0, y, a, b };
    } else {
      const trunk = K === "chest" || K === "abd" || isFootF(f);
      for (let t = trunk ? -0.3 : 0.1; t <= (trunk ? 1.3 : 0.9); t += 0.02) {
        const y = y0 + (y1 - y0) * t;
        if (y < lh / 2 + 4 || y > MH - lh / 2 - 4) continue;
        const [a, b] = span(y);
        const rl = a - GAP - lw + PAD;
        const rr = MW + PAD - (b + GAP + lw);
        const room = Math.min(show.l ? rl : 1e9, show.r ? rr : 1e9);
        if (room < 4) continue;
        const out = t < 0 || t > 1;
        const sc = Math.min(room, 40) - Math.abs(y - pref) * 0.25 - (out ? 30 : 0);
        if (!best || sc > best.sc) best = { sc, y, a, b };
      }
    }
    if (!best) return off();
    L.style.left = `${best.a - GAP}px`;
    L.style.top = `${best.y}px`;
    R.style.left = `${best.b + GAP}px`;
    R.style.top = `${best.y}px`;
    L.classList.toggle("is-on", show.l);
    R.classList.toggle("is-on", show.r);
  }
}

/** The views a whole-figure part zooms into, for the offer. */
export const ZOOMS = ZOOM;
export { DETAILS };
/** Smooth outline path of an upright glyph (the small "how it is seen" picture). */
export const glyphPath = smoothPath;
